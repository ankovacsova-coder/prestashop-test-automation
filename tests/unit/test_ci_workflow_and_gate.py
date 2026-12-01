"""Leak gate, job summary and structural checks of the CI workflow (4.7, R-ART-09, R-REP-01)."""

import re
from pathlib import Path

import pytest

from config.settings import CI_ONLY_JOB_TIMEOUT_MINUTES, JOB_TIMEOUT_MINUTES, PROJECT_ROOT
from scripts import check_run_outputs as gate
from scripts import write_job_summary as summary

FAKE_KEY = "FAKEKEY1234567890"  # not a real credential
WORKFLOW = PROJECT_ROOT / ".github" / "workflows" / "tests.yml"
ENV = {"PRESTASHOP_READ_API_KEY": FAKE_KEY}


def _write(path: Path, content: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


# --- leak gate ---------------------------------------------------------------------------------


def test_clean_results_pass(tmp_path: Path) -> None:
    _write(
        tmp_path / "allure-results" / "a-result.json", '{"name": "test_home", "status": "passed"}'
    )
    assert gate.scan_directories([tmp_path / "allure-results"], ENV) == {}


@pytest.mark.parametrize(
    "content",
    [
        "contact: jane.doe@example.com",
        "password=hunter2hunter2",
        "Authorization: Basic Zm9vOmJhcg==",
        "Cookie: session=abcdef123456",
        f"key {FAKE_KEY} in text",
    ],
)
def test_leaks_in_text_files_are_found(tmp_path: Path, content: str) -> None:
    _write(tmp_path / "out" / "log.txt", content)
    assert gate.scan_directories([tmp_path / "out"], ENV)


def test_secret_value_in_a_binary_file_is_found(tmp_path: Path) -> None:
    _write(tmp_path / "out" / "blob.bin", b"\x00\x01" + FAKE_KEY.encode() + b"\x00")
    assert gate.scan_directories([tmp_path / "out"], ENV) == {
        (tmp_path / "out" / "blob.bin").as_posix(): ["secret_value"]
    }


@pytest.mark.parametrize("name", ["debug.zip", "network.har", "storage_state.json", "x.trace"])
def test_forbidden_artifact_names_are_found(tmp_path: Path, name: str) -> None:
    _write(tmp_path / "out" / name, "{}")
    assert "forbidden_artifact" in next(
        iter(gate.scan_directories([tmp_path / "out"], ENV).values())
    )


def test_findings_never_contain_the_matched_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(tmp_path / "out" / "log.txt", f"key {FAKE_KEY} and jane.doe@example.com")
    monkeypatch.setenv("PRESTASHOP_READ_API_KEY", FAKE_KEY)
    assert gate.main([str(tmp_path / "out")]) == 1
    captured = capsys.readouterr()
    assert FAKE_KEY not in captured.err + captured.out
    assert "jane.doe" not in captured.err + captured.out


def test_missing_directories_are_ignored_and_pass(tmp_path: Path) -> None:
    assert gate.main([str(tmp_path / "absent")]) == 0


# --- job summary -------------------------------------------------------------------------------


def test_summary_lists_failed_names_only_with_artifacts_link(tmp_path: Path) -> None:
    junit = _write(
        tmp_path / "junit.xml",
        "<testsuites><testsuite>"
        '<testcase classname="tests.ui.test_a" name="test_ok"/>'
        '<testcase classname="tests.ui.test_a" name="test_bad_one">'
        '<failure message="secret message jane.doe@example.com"/></testcase>'
        "</testsuite></testsuites>",
    )
    assert junit.exists()
    text = summary.render(
        tmp_path,
        {
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_REPOSITORY": "o/r",
            "GITHUB_RUN_ID": "42",
        },
        "nightly",
    )
    assert "test\\_bad\\_one" in text
    assert "test\\_ok" not in text
    assert "jane.doe" not in text
    assert "https://github.com/o/r/actions/runs/42#artifacts" in text
    assert "42" in text


def test_summary_caps_the_failed_list(tmp_path: Path) -> None:
    cases = "".join(
        f'<testcase classname="t" name="n{i}"><failure message="x"/></testcase>' for i in range(60)
    )
    _write(tmp_path / "junit.xml", f"<testsuites><testsuite>{cases}</testsuite></testsuites>")
    text = summary.render(tmp_path, {}, None)
    assert text.count("n5") < 60
    assert "n59" not in text


def test_summary_without_junit_does_not_fail(tmp_path: Path) -> None:
    assert isinstance(summary.render(tmp_path, {}, None), str)


# --- workflow structure ------------------------------------------------------------------------

RAW = WORKFLOW.read_text(encoding="utf-8")
TEXT = "\n".join(line for line in RAW.splitlines() if not line.lstrip().startswith("#")) + "\n"


def _jobs() -> dict[str, str]:
    body = TEXT.split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([A-Za-z0-9_-]+):\n", body, flags=re.MULTILINE)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}


def test_expected_jobs_exist() -> None:
    assert set(_jobs()) == {
        "test-code-checks", "pr_smoke", "nightly-api", "nightly-ui",
        "quarantine", "diagnostic", "pre_submission-critical",
    }  # fmt: skip


def test_default_permissions_are_read_only() -> None:
    header = TEXT.split("\njobs:\n", 1)[0]
    assert re.search(r"^permissions:\n  contents: read\n(?!  )", header, re.MULTILINE)
    assert not re.search(r"^\s+permissions:", TEXT.split("\njobs:\n", 1)[1], re.MULTILINE)


def test_forbidden_constructs_are_absent() -> None:
    for forbidden in (
        "pull_request_target",
        "continue-on-error",
        "environment:",
        "toJSON(secrets)",
    ):
        assert forbidden not in TEXT
    assert "secrets: inherit" not in TEXT


def test_timeouts_match_the_strategy() -> None:
    expected = {
        "test-code-checks": JOB_TIMEOUT_MINUTES["test_code_checks"],
        "pr_smoke": JOB_TIMEOUT_MINUTES["pr_smoke"],
        "nightly-api": JOB_TIMEOUT_MINUTES["nightly"],
        "nightly-ui": JOB_TIMEOUT_MINUTES["nightly"],
        "pre_submission-critical": JOB_TIMEOUT_MINUTES["pre_submission"],
        "quarantine": CI_ONLY_JOB_TIMEOUT_MINUTES["quarantine"],
        "diagnostic": CI_ONLY_JOB_TIMEOUT_MINUTES["diagnostic"],
    }
    for name, body in _jobs().items():
        assert f"timeout-minutes: {expected[name]}\n" in body, name


def test_secrets_only_in_step_level_env() -> None:
    header = TEXT.split("\njobs:\n", 1)[0]
    assert "secrets." not in header
    for name, body in _jobs().items():
        for match in re.finditer(r"^(\s*)\S.*secrets\.\w+", body, re.MULTILINE):
            assert len(match.group(1)) >= 10, f"{name}: secret above step level"
        job_level = body.split("    steps:\n", 1)[0]
        assert "secrets." not in job_level, name


def test_pr_smoke_is_not_run_for_forks() -> None:
    body = _jobs()["pr_smoke"]
    assert "github.event.pull_request.head.repo.full_name == github.repository" in body
    assert "github.event_name == 'workflow_dispatch'" in body


def test_retention_always_comes_from_the_policy() -> None:
    assert "retention-days:" in TEXT
    for match in re.finditer(r"retention-days: (\$\{\{ [\w.]+ \}\}|\S+)", TEXT):
        assert match.group(1).startswith("${{ steps.policy.outputs."), match.group(0)


def test_every_upload_is_gated_by_the_leak_gate() -> None:
    for name, body in _jobs().items():
        if "upload-artifact" not in body:
            continue
        assert "id: leakcheck" in body, name
        for step in body.split("      - ")[1:]:
            if "upload-artifact" in step:
                assert "steps.leakcheck.outcome == 'success'" in step, name


def test_raw_result_directories_are_only_uploaded_after_the_gate() -> None:
    assert "check_run_outputs" in TEXT
    assert "trace" not in TEXT.lower().replace("traceback", "")


def test_quarantine_waits_for_both_nightly_jobs() -> None:
    body = _jobs()["quarantine"]
    assert "needs: [nightly-api, nightly-ui]" in body
    assert "!cancelled()" in body


def test_triggers() -> None:
    header = TEXT.split("\njobs:\n", 1)[0]
    for trigger in ("pull_request:", "push:", "schedule:", "workflow_dispatch:"):
        assert trigger in header
    assert re.search(r"cron: '\d+ \d+ \* \* \*'", header)


def test_ui_is_serial_and_api_parallelism_is_capped() -> None:
    jobs = _jobs()
    assert "--maxprocesses 4" in jobs["nightly-api"]
    for name in ("pr_smoke", "nightly-ui", "quarantine", "diagnostic", "pre_submission-critical"):
        assert "-n " not in jobs[name], name


def test_every_action_is_pinned_to_a_full_sha() -> None:
    uses = re.findall(r"^\s*(?:- )?uses:\s*(\S+)", TEXT, re.MULTILINE)
    assert uses
    for reference in uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", reference), reference
    commented = re.findall(r"^\s*(?:- )?uses:\s*\S+\s+# v\d+\.\d+\.\d+$", RAW, re.MULTILINE)
    assert len(commented) == len(uses)


def test_summary_step_receives_the_leak_gate_outcome() -> None:
    for name, body in _jobs().items():
        if "write_job_summary" in body:
            assert "LEAK_GATE_OUTCOME: ${{ steps.leakcheck.outcome }}" in body, name


def test_python_range_matches_the_ci_version() -> None:
    pyproject = (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'requires-python = ">=3.14,<3.15"' in pyproject


def test_summary_states_withheld_artifacts_when_the_leak_gate_failed(tmp_path: Path) -> None:
    env = {
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": "o/r",
        "GITHUB_RUN_ID": "7",
    }
    withheld = summary.render(tmp_path, {**env, "LEAK_GATE_OUTCOME": "failure"}, None)
    assert "Artifacts withheld: leak gate failed" in withheld
    assert "#artifacts" not in withheld
    ok = summary.render(tmp_path, {**env, "LEAK_GATE_OUTCOME": "success"}, None)
    assert "#artifacts" in ok
    assert "withheld" not in ok
