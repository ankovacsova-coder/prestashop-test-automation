"""Leak gate, job summary and structural checks of the CI workflow (4.7, R-ART-09, R-REP-01)."""

import re
from pathlib import Path

import pytest

from config import settings
from config.settings import (
    CI_ONLY_JOB_TIMEOUT_MINUTES,
    JOB_TIMEOUT_MINUTES,
    NIGHTLY_CRON,
    PROJECT_ROOT,
    REGISTRATION_CRON,
    REGISTRATION_LOCK_GROUP,
    REGISTRATION_LOCK_VAR,
)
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


def _registration_run(tmp_path: Path, outcome: str, failing: bool) -> str:
    case = (
        '<testcase classname="tests.ui.test_registration" name="test_new_customer_registers">'
        + ('<failure message="ps-reg-x@example.com"/>' if failing else "")
        + "</testcase>"
    )
    _write(tmp_path / "junit.xml", f"<testsuites><testsuite>{case}</testsuite></testsuites>")
    _write(tmp_path / settings.RUN_METADATA_FILE, f'{{"suite": "x", "outcome": "{outcome}"}}')
    env = {
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": "o/r",
        "GITHUB_RUN_ID": "987654",
        "LEAK_GATE_OUTCOME": "success",
    }
    return summary.render(tmp_path, env, "scheduled_registration")


@pytest.mark.parametrize(("outcome", "failing"), [("failed", True), ("passed", False)])
def test_registration_summary_is_a_safe_text_only(
    tmp_path: Path, outcome: str, failing: bool
) -> None:
    # R-STATE-05: run_id plus one statement; no test names, messages, links, or artifacts.
    text = _registration_run(tmp_path, outcome, failing)
    assert "run_id: `987654`" in text
    for forbidden in ("test_new_customer", "ps-reg", "example.com", "http", "#artifacts"):
        assert forbidden not in text
    uncertain = "Uncertain account state" in text
    assert uncertain is failing
    assert ("Registration and sign-in to the new account passed." in text) is not failing


def test_registration_summary_never_claims_success_without_a_passed_outcome(
    tmp_path: Path,
) -> None:
    assert "Uncertain account state" in _registration_run(tmp_path, "no_tests_collected", False)


def test_generated_identifiers_fail_only_when_forbidden(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Prefixes are looped, not parametrized, so they never appear in this run's own results.
    for index, prefix in enumerate(settings.GENERATED_IDENTIFIER_PREFIXES):
        out = tmp_path / str(index)
        _write(out / "a-result.json", f'{{"name": "{prefix}2026-12-07-1"}}')
        assert gate.scan_directories([out], {}) == {}
        assert gate.scan_directories([out], {}, settings.GENERATED_IDENTIFIER_PREFIXES) == {
            (out / "a-result.json").as_posix(): ["generated_identifier"]
        }
        assert gate.main(["--forbid-generated-identifiers", str(out)]) == 1
        assert "2026-12-07" not in capsys.readouterr().err
        assert gate.main([str(out)]) == 0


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
        "quarantine", "diagnostic", "pre_submission-critical", "scheduled_registration",
        "publish-dashboard",
    }  # fmt: skip


TEST_JOBS = ("pr_smoke", "nightly-api", "nightly-ui", "quarantine", "diagnostic",
             "pre_submission-critical", "scheduled_registration")  # fmt: skip


def test_default_permissions_are_read_only() -> None:
    header = TEXT.split("\njobs:\n", 1)[0]
    assert re.search(r"^permissions:\n  contents: read\n(?!  )", header, re.MULTILINE)
    for name, body in _jobs().items():
        if name == "publish-dashboard":
            assert re.search(r"^    permissions:\n      contents: write\n(?!      )", body, re.M)
        else:
            assert not re.search(r"^\s+permissions:", body, re.MULTILINE), name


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
        "scheduled_registration": JOB_TIMEOUT_MINUTES["scheduled_registration"],
        "publish-dashboard": CI_ONLY_JOB_TIMEOUT_MINUTES["publish_dashboard"],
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
    assert re.findall(r"cron: '([^']+)'", header) == [NIGHTLY_CRON, REGISTRATION_CRON]


def test_ui_is_serial_and_api_parallelism_is_capped() -> None:
    jobs = _jobs()
    assert "--maxprocesses 4" in jobs["nightly-api"]
    for name in (
        "pr_smoke",
        "nightly-ui",
        "quarantine",
        "diagnostic",
        "pre_submission-critical",
        "scheduled_registration",
    ):
        assert "-n " not in jobs[name], name


# --- scheduled registration (R-STATE-02, R-STATE-04, R-STATE-05, R-STATE-06) -------------------


def test_registration_is_never_dispatchable() -> None:
    header = TEXT.split("\njobs:\n", 1)[0]
    options = re.search(r"options: \[(.*)\]", header)
    assert options
    assert "registration" not in options.group(1)
    body = _jobs()["scheduled_registration"]
    condition = re.search(r"^    if: (.*)$", body, re.MULTILINE)
    assert condition
    assert condition.group(1) == (
        "${{ github.event_name == 'schedule' && github.event.schedule == '0 6 * * 1' }}"
    )


def test_registration_job_has_its_own_lock_and_mirrors_it() -> None:
    body = _jobs()["scheduled_registration"]
    assert (
        f"    concurrency:\n      group: {REGISTRATION_LOCK_GROUP}\n"
        "      cancel-in-progress: false\n"
    ) in body
    group = re.search(r"^      group: (\S+)$", body, re.MULTILINE)
    lock = re.search(rf"^      {REGISTRATION_LOCK_VAR}: (\S+)$", body, re.MULTILINE)
    assert group
    assert lock
    assert lock.group(1) == group.group(1)
    assert "      TEST_SUITE: scheduled_registration\n" in body


def test_registration_job_runs_once_without_retry_or_secrets() -> None:
    body = _jobs()["scheduled_registration"]
    run = next(s for s in _steps(body) if s.startswith("name: Run tests"))
    assert run.rstrip().endswith("run: python -m pytest tests/ui -m registration")
    assert "run_pytest_with_infra_retry" not in body
    assert "--reruns" not in body
    assert "secrets." not in body
    assert "--suite scheduled_registration" in body
    assert "test-results/artifacts/" not in body
    assert "retry-first-attempt" not in body


def test_generated_identifiers_are_forbidden_in_state_changing_outputs() -> None:
    jobs = _jobs()
    for name in ("scheduled_registration", "nightly-ui"):
        gate_step = next(s for s in _steps(jobs[name]) if s.startswith("name: Leak gate"))
        assert "check_run_outputs --forbid-generated-identifiers" in gate_step, name


def _evaluate(condition: str, context: dict[str, str]) -> bool:
    """Evaluates a workflow `if` expression for the given event; enough for this workflow only."""
    expression = condition.strip()
    expression = expression.removeprefix("${{").removesuffix("}}")
    expression = re.sub(r"\s+", " ", expression)
    expression = expression.replace("!cancelled()", "True").replace("always()", "True")
    for key, value in context.items():
        expression = expression.replace(key, repr(value))
    expression = expression.replace("&&", " and ").replace("||", " or ")
    expression = re.sub(r"!(?!=)", " not ", expression)
    assert re.fullmatch(r"[\w\s'()=!.*/-]*", expression), expression
    return bool(eval(expression, {"__builtins__": {}}, {}))


def _job_condition(body: str) -> str:
    folded = re.search(r"^    if: >-\n(.*?)\n    (?=\S)", body, re.MULTILINE | re.DOTALL)
    if folded:
        return folded.group(1)
    single = re.search(r"^    if: (.*)$", body, re.MULTILINE)
    return single.group(1) if single else "True"


def _started_jobs(event: str, schedule: str = "", suite: str = "") -> set[str]:
    context = {
        "github.event.pull_request.head.repo.full_name": "o/r",
        "github.repository": "o/r",
        "github.event_name": event,
        "github.event.schedule": schedule,
        "inputs.suite": suite,
    }
    return {
        name
        for name, body in _jobs().items()
        if name != "test-code-checks" and _evaluate(_job_condition(body), context)
    }


def test_the_weekly_cron_starts_only_registration_and_its_dashboard_record() -> None:
    assert _started_jobs("schedule", REGISTRATION_CRON) == {
        "scheduled_registration",
        "publish-dashboard",
    }


def test_the_nightly_cron_never_starts_registration() -> None:
    assert _started_jobs("schedule", NIGHTLY_CRON) == {
        "nightly-api",
        "nightly-ui",
        "quarantine",
        "publish-dashboard",
    }


@pytest.mark.parametrize(
    "suite", ["pr_smoke", "nightly", "quarantine", "diagnostic", "pre_submission"]
)
def test_dispatch_and_pull_requests_never_start_registration(suite: str) -> None:
    assert "scheduled_registration" not in _started_jobs("workflow_dispatch", suite=suite)
    assert "scheduled_registration" not in _started_jobs("pull_request")
    assert "scheduled_registration" not in _started_jobs("push")


def test_suite_marker_expressions_match_the_strategy() -> None:
    # Suite selection table in 4.4.
    jobs = _jobs()
    assert '-m "smoke and not quarantine"' in jobs["pr_smoke"]
    assert (
        '-m "($MARKER_EXPRESSION) and not registration and not order_confirmation"'
        in jobs["diagnostic"]
    )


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


# --- dashboard publication (6.1-6.3, R-REP-02, R-REP-03) ---------------------------------------


def _steps(body: str) -> list[str]:
    return body.split("\n      - ")[1:]


def test_every_test_job_records_the_pipeline_start_first() -> None:
    jobs = _jobs()
    for name in TEST_JOBS:
        first = _steps(jobs[name])[0]
        assert first.startswith("name: Record pipeline start"), name
        assert "PIPELINE_STARTED_AT=" in first, name
        assert "$GITHUB_ENV" in first, name
    assert "PIPELINE_STARTED_AT" not in jobs["test-code-checks"]


def test_publish_runs_after_tests_but_never_for_diagnostic_or_forks() -> None:
    body = _jobs()["publish-dashboard"]
    needs = re.search(r"^    needs: \[(.*)\]$", body, re.MULTILINE)
    assert needs
    assert {n.strip() for n in needs.group(1).split(",")} == set(TEST_JOBS) - {"diagnostic"}
    condition = body.split("    if: >-\n", 1)[1].split("    runs-on:", 1)[0]
    assert "!cancelled()" in condition
    assert "always()" not in condition
    assert "github.event.pull_request.head.repo.full_name == github.repository" in condition
    assert "inputs.suite != 'diagnostic'" in condition
    assert "push" not in condition


def test_publish_concurrency_never_cancels() -> None:
    body = _jobs()["publish-dashboard"]
    assert "    concurrency:\n      group: gh-pages\n      cancel-in-progress: false\n" in body


def test_publish_token_is_only_in_the_push_step() -> None:
    body = _jobs()["publish-dashboard"]
    assert "persist-credentials: false" in body
    holders = [s for s in _steps(body) if "GITHUB_TOKEN" in s or "github.token" in s]
    assert len(holders) == 1
    assert holders[0].startswith("name: Publish to gh-pages")
    assert "--force-with-lease=" in holders[0]
    assert "secrets.GITHUB_TOKEN" in holders[0]


def test_publish_pipeline_order_and_checks() -> None:
    steps = _steps(_jobs()["publish-dashboard"])
    order = [
        "download-artifact",
        "scripts.sanitize_allure_results",
        "refs/heads/gh-pages",
        "npm ci --ignore-scripts",
        "allure generate",
        "scripts.strip_report_analytics",
        "scripts.prune_allure_history",
        "scripts.build_dashboard_metrics",
        "scripts.check_published_report",
        "commit -q",
        "git -C site push",
    ]
    positions = [next(i for i, s in enumerate(steps) if marker in s) for marker in order]
    assert positions == sorted(positions)
    check = next(s for s in steps if "scripts.check_published_report" in s)
    for name in (
        "PRESTASHOP_READ_API_KEY",
        "STANDARD_CUSTOMER_EMAIL",
        "STANDARD_CUSTOMER_PASSWORD",
    ):
        assert f"{name}: ${{{{ secrets.{name} }}}}" in check
    assert positions[-2] == positions[-3] + 1


def test_publish_restores_only_published_content_and_cleans_the_generate_env() -> None:
    body = _jobs()["publish-dashboard"]
    assert "for keep in dashboard-history reports pre-submission; do" in body
    assert "env -i " in body
    assert "GIT_DIR=/nonexistent" in body
    assert "pattern: '{raw-allure-results,junit-metadata}-*'" in body
    assert "pr_smoke|nightly|quarantine|pre_submission|scheduled_registration) ;;" in body
