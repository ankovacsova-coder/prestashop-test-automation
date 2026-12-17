"""Leak gate, job summary and structural checks of the CI workflow (4.7, R-ART-09, R-REP-01)."""

import json
import re
from pathlib import Path

import pytest

from config import settings
from config.settings import (
    CI_ONLY_JOB_TIMEOUT_MINUTES,
    DEDICATED_ACCOUNT_LOCK_GROUP,
    JOB_TIMEOUT_MINUTES,
    NIGHTLY_CRON,
    ORDER_CONFIRMATION_LOCK_VAR,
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
            "LEAK_GATE_OUTCOME": "success",
        },
        "nightly",
    )
    assert "test\\_bad\\_one" in text
    assert "test\\_ok" not in text
    assert "jane.doe" not in text
    assert "https://github.com/o/r/actions/runs/42#artifacts" in text
    assert "42" in text


@pytest.mark.parametrize("gate", ["failure", "skipped", ""])
def test_summary_withholds_failed_ids_unless_the_leak_gate_passed(
    tmp_path: Path, gate: str
) -> None:
    _write(
        tmp_path / "junit.xml",
        '<testsuites><testsuite><testcase classname="tests.ui.test_a" name="test_bad_one">'
        '<failure message="x"/></testcase></testsuite></testsuites>',
    )
    env = {"GITHUB_RUN_ID": "42", "GITHUB_RUN_ATTEMPT": "2", "GITHUB_JOB": "nightly-ui"}
    text = summary.render(tmp_path, {**env, "LEAK_GATE_OUTCOME": gate}, "nightly")
    assert "test\\_bad\\_one" not in text
    assert "1 failed test(s); test ids withheld" in text
    assert "run_id `42`, run_attempt `2`, job `nightly-ui`" in text


def test_summary_never_guesses_the_attempt(tmp_path: Path) -> None:
    _write(
        tmp_path / "junit.xml",
        '<testsuites><testsuite><testcase classname="t" name="n"><failure message="x"/>'
        "</testcase></testsuite></testsuites>",
    )
    text = summary.render(tmp_path, {"GITHUB_RUN_ID": "42", "LEAK_GATE_OUTCOME": "success"}, None)
    assert "run_attempt `unknown`, job `unknown`" in text


def test_summary_caps_the_failed_list(tmp_path: Path) -> None:
    cases = "".join(
        f'<testcase classname="t" name="n{i}"><failure message="x"/></testcase>' for i in range(60)
    )
    _write(tmp_path / "junit.xml", f"<testsuites><testsuite>{cases}</testsuite></testsuites>")
    text = summary.render(tmp_path, {"LEAK_GATE_OUTCOME": "success"}, None)
    assert text.count("n5") < 60
    assert "n59" not in text
    assert "n49" in text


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


def test_confirmation_url_fragments_fail_only_when_forbidden(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Fragments are looped, not parametrized, so they never appear in this run's own results.
    for index, fragment in enumerate(settings.CONFIRMATION_URL_FRAGMENTS):
        out = tmp_path / str(index)
        _write(out / "junit.xml", f'<failure message="redirected to {fragment}QZX"/>')
        assert gate.scan_directories([out], {}) == {}
        assert gate.scan_directories(
            [out], {}, confirmation_fragments=settings.CONFIRMATION_URL_FRAGMENTS
        ) == {(out / "junit.xml").as_posix(): ["confirmation_url"]}
        assert gate.main(["--forbid-generated-identifiers", str(out)]) == 1
        err = capsys.readouterr().err
        assert "confirmation_url" in err
        assert "QZX" not in err
        assert gate.main([str(out)]) == 0


def test_strict_gate_passes_a_clean_folder(tmp_path: Path) -> None:
    out = tmp_path / "clean"
    _write(out / "a-result.json", '{"name": "test_order_confirmation", "status": "passed"}')
    _write(out / "junit.xml", '<testsuite tests="1" failures="0"/>')

    assert gate.main(["--forbid-generated-identifiers", str(out)]) == 0


# --- workflow structure ------------------------------------------------------------------------

RAW = WORKFLOW.read_text(encoding="utf-8")
TEXT = "\n".join(line for line in RAW.splitlines() if not line.lstrip().startswith("#")) + "\n"
ACTIONS_DIR = PROJECT_ROOT / ".github" / "actions"
ACTION_RAW = {
    path.parent.name: path.read_text(encoding="utf-8")
    for path in sorted(ACTIONS_DIR.glob("*/action.yml"))
}
ACTION_TEXT = {
    name: "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#")) + "\n"
    for name, raw in ACTION_RAW.items()
}
FINISH = ACTION_TEXT["finish-test-job"]
PREPARE = ACTION_TEXT["prepare-test-job"]


def _action_steps(text: str) -> list[str]:
    return text.split("\n    - ")[1:]


def _jobs() -> dict[str, str]:
    body = TEXT.split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([A-Za-z0-9_-]+):\n", body, flags=re.MULTILINE)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}


def test_expected_jobs_exist() -> None:
    assert set(_jobs()) == {
        "test-code-checks", "pr_smoke", "nightly-api", "nightly-ui",
        "quarantine", "diagnostic", "pre_submission-critical", "order_confirmation",
        "scheduled_registration", "publish-dashboard",
    }  # fmt: skip


TEST_JOBS = ("pr_smoke", "nightly-api", "nightly-ui", "quarantine", "diagnostic",
             "pre_submission-critical", "order_confirmation", "scheduled_registration")  # fmt: skip


def test_default_permissions_are_read_only() -> None:
    header = TEXT.split("\njobs:\n", 1)[0]
    assert re.search(r"^permissions:\n  contents: read\n(?!  )", header, re.MULTILINE)
    for name, body in _jobs().items():
        if name == "publish-dashboard":
            assert re.search(r"^    permissions:\n      contents: write\n(?!      )", body, re.M)
        else:
            assert not re.search(r"^\s+permissions:", body, re.MULTILINE), name


def test_forbidden_constructs_are_absent() -> None:
    for text in (TEXT, *ACTION_TEXT.values()):
        for forbidden in (
            "pull_request_target",
            "continue-on-error",
            "environment:",
            "toJSON(secrets)",
        ):
            assert forbidden not in text
        assert "secrets: inherit" not in text


def test_timeouts_match_the_strategy() -> None:
    expected = {
        "test-code-checks": JOB_TIMEOUT_MINUTES["test_code_checks"],
        "pr_smoke": JOB_TIMEOUT_MINUTES["pr_smoke"],
        "nightly-api": JOB_TIMEOUT_MINUTES["nightly"],
        "nightly-ui": JOB_TIMEOUT_MINUTES["nightly"],
        "pre_submission-critical": JOB_TIMEOUT_MINUTES["pre_submission"],
        "quarantine": CI_ONLY_JOB_TIMEOUT_MINUTES["quarantine"],
        "diagnostic": CI_ONLY_JOB_TIMEOUT_MINUTES["diagnostic"],
        "order_confirmation": CI_ONLY_JOB_TIMEOUT_MINUTES["order_confirmation"],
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
    assert "retention-days:" not in TEXT
    retention = re.findall(r"retention-days: (\S+(?: \S+ \}\})?)", FINISH)
    assert retention
    for value in retention:
        assert value in (
            "${{ inputs.metadata_retention_days }}",
            "${{ inputs.detailed_artifact_retention_days }}",
        ), value
    for name in TEST_JOBS:
        finish = _finish_step(_jobs()[name])
        for output in ("metadata_retention_days", "detailed_artifact_retention_days"):
            assert f"{output}: ${{{{ steps.policy.outputs.{output} }}}}" in finish, name


def test_every_upload_is_gated_by_the_policy_and_the_leak_gate() -> None:
    assert "upload-artifact" not in TEXT.split("\n  publish-dashboard:\n", 1)[0]
    uploads = [s for s in _action_steps(FINISH) if "upload-artifact" in s]
    assert len(uploads) == 4
    for step in uploads:
        assert "always() && " in step
        assert "inputs.policy_outcome == 'success'" in step
        assert "inputs.leak_gate_outcome == 'success'" in step
    for name in TEST_JOBS:
        body = _jobs()[name]
        assert "id: leakcheck" in body, name
        assert "id: policy" in body, name
        finish = _finish_step(body)
        assert "policy_outcome: ${{ steps.policy.outcome }}" in finish, name
        assert "leak_gate_outcome: ${{ steps.leakcheck.outcome }}" in finish, name


def _finish_step(body: str) -> str:
    finishes = [s for s in _steps(body) if "uses: ./.github/actions/finish-test-job" in s]
    assert len(finishes) == 1
    return finishes[0]


def test_every_test_job_uses_the_shared_actions_and_finishes_last() -> None:
    jobs = _jobs()
    chromium_jobs = set(TEST_JOBS) - {"nightly-api", "diagnostic"}
    for name in TEST_JOBS:
        steps = _steps(jobs[name])
        prepares = [s for s in steps if "uses: ./.github/actions/prepare-test-job" in s]
        assert len(prepares) == 1, name
        assert ("browser: chromium" in prepares[0]) == (name in chromium_jobs), name
        assert steps[1].startswith("uses: actions/checkout@"), name
        assert steps[2] == prepares[0], name
        assert steps[-1] == _finish_step(jobs[name]), name
        assert steps[-1].startswith("name: Finish test job\n        if: ${{ always() }}\n"), name
        for step_name in ("name: Run tests", "name: Leak gate", "name: Reporting policy"):
            assert sum(s.startswith(step_name) for s in steps) == 1, (name, step_name)
    diagnostic = _steps(jobs["diagnostic"])
    names = [s.split("\n", 1)[0] for s in diagnostic]
    assert names.index("name: Validate inputs") < names.index("name: Install browser")


def test_shared_actions_never_receive_secrets() -> None:
    assert set(ACTION_TEXT) == {"prepare-test-job", "finish-test-job"}
    for name, text in ACTION_TEXT.items():
        assert "using: composite" in text, name
        assert "secrets." not in text, name
        assert "GITHUB_TOKEN" not in text, name
        assert "github.token" not in text, name
    for name in TEST_JOBS:
        for step in _steps(_jobs()[name]):
            if "uses: ./.github/actions/" in step:
                assert "secrets." not in step, name


def test_shared_actions_pass_inputs_to_shell_only_through_env() -> None:
    for name, text in ACTION_TEXT.items():
        for step in _action_steps(text):
            run = step.split("run:", 1)[1] if "run:" in step else ""
            assert "${{" not in run, name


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
        "order_confirmation",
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
    for name in ("scheduled_registration", "order_confirmation", "nightly-ui"):
        gate_step = next(s for s in _steps(jobs[name]) if s.startswith("name: Leak gate"))
        assert "check_run_outputs --forbid-generated-identifiers" in gate_step, name


def _evaluate(condition: str, context: dict[str, object]) -> bool:
    """Evaluates a workflow `if` expression for the given event; enough for this workflow only."""
    expression = condition.strip()
    expression = expression.removeprefix("${{").removesuffix("}}")
    expression = re.sub(r"\s+", " ", expression)
    expression = expression.replace("!cancelled()", "True").replace("always()", "True")
    for key, value in context.items():
        expression = expression.replace(key, repr(value))
    expression = re.sub(r"\btrue\b", "True", expression)
    expression = re.sub(r"\bfalse\b", "False", expression)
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


def _started_jobs(
    event: str, schedule: str = "", suite: str = "", confirm_order: bool = False
) -> set[str]:
    """Jobs whose `if` holds; `needs` results are not evaluated here."""
    context: dict[str, object] = {
        "github.event.pull_request.head.repo.full_name": "o/r",
        "github.repository": "o/r",
        "github.event_name": event,
        "github.event.schedule": schedule,
        "inputs.suite": suite,
        "inputs.confirm_order": confirm_order,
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
    local = {f"./.github/actions/{name}" for name in ACTION_TEXT}
    total = 0
    for text, raw in ((TEXT, RAW), *((ACTION_TEXT[n], ACTION_RAW[n]) for n in ACTION_TEXT)):
        uses = [u for u in re.findall(r"^\s*(?:- )?uses:\s*(\S+)", text, re.MULTILINE)]
        remote = [u for u in uses if u not in local]
        total += len(remote)
        for reference in remote:
            assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", reference), reference
        commented = re.findall(r"^\s*(?:- )?uses:\s*\S+\s+# v\d+\.\d+\.\d+$", raw, re.MULTILINE)
        assert len(commented) == len(remote)
    assert total


def test_summary_step_receives_the_leak_gate_outcome() -> None:
    assert "write_job_summary" not in TEXT
    summary_step = next(s for s in _action_steps(FINISH) if s.startswith("name: Job summary"))
    assert "if: ${{ always() }}" in summary_step
    assert "LEAK_GATE_OUTCOME: ${{ inputs.leak_gate_outcome }}" in summary_step
    assert "python -m scripts.write_job_summary" in summary_step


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
        "refs/heads/evidence",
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


def test_publish_reads_evidence_without_a_token_and_never_fails_on_it() -> None:
    steps = _steps(_jobs()["publish-dashboard"])
    read = next(s for s in steps if s.startswith("name: Read triage evidence"))
    assert "set -uo pipefail" in read
    assert "set -e" not in read
    assert "GITHUB_TOKEN" not in read
    assert "state=unavailable" in read
    assert "evidence-read" in read
    assert "site/" not in read
    build_step = next(s for s in steps if "scripts.build_dashboard_metrics" in s)
    assert "EVIDENCE_STATE: ${{ steps.evidence.outputs.state || 'unavailable' }}" in build_step
    assert '--evidence-state "$EVIDENCE_STATE"' in build_step


# --- order confirmation (R-STATE-03 to R-STATE-06, R-PAR-03) -----------------------------------


def _header() -> str:
    return TEXT.split("\njobs:\n", 1)[0]


def test_confirm_order_input_is_a_boolean_defaulting_to_false() -> None:
    block = _header().split("      confirm_order:\n", 1)[1].split("\n\n", 1)[0]
    fields = dict(re.findall(r"^        (\w+): (.*)$", block, re.MULTILINE))
    assert fields["type"] == "boolean"
    assert fields["default"] == "false"
    assert fields["required"] == "false"


def test_order_job_condition_and_needs() -> None:
    body = _jobs()["order_confirmation"]
    assert re.sub(r"\s+", " ", _job_condition(body)).strip() == (
        "${{ github.event_name == 'workflow_dispatch' && inputs.suite == 'pre_submission' "
        "&& inputs.confirm_order == true }}"
    )
    # Default `needs` semantics: the job runs only if pre_submission-critical succeeded.
    assert "    needs: pre_submission-critical\n" in body
    for relaxing in ("always()", "!cancelled()", "failure()", "success() ||"):
        assert relaxing not in _job_condition(body)


def test_order_job_shares_the_dedicated_account_lock_and_mirrors_it() -> None:
    jobs = _jobs()
    lock_block = (
        f"    concurrency:\n      group: {DEDICATED_ACCOUNT_LOCK_GROUP}\n"
        "      cancel-in-progress: false\n"
    )
    assert lock_block in jobs["order_confirmation"]
    assert lock_block in jobs["pre_submission-critical"]
    body = jobs["order_confirmation"]
    group = re.search(r"^      group: (\S+)$", body, re.MULTILINE)
    lock = re.search(rf"^      {ORDER_CONFIRMATION_LOCK_VAR}: (\S+)$", body, re.MULTILINE)
    assert group
    assert lock
    assert lock.group(1) == group.group(1) == DEDICATED_ACCOUNT_LOCK_GROUP
    assert "      TEST_SUITE: pre_submission\n" in body
    assert "      TEST_ENV: training\n" in body


def test_order_job_runs_once_without_retry_and_with_only_its_secrets() -> None:
    body = _jobs()["order_confirmation"]
    run = next(s for s in _steps(body) if s.startswith("name: Run tests"))
    assert run.rstrip().endswith("run: python -m pytest tests/ui -m order_confirmation")
    for forbidden in ("run_pytest_with_infra_retry", "--reruns", "retry-first-attempt", "-n "):
        assert forbidden not in body, forbidden
    assert set(re.findall(r"secrets\.(\w+)", body)) == {
        "PRESTASHOP_READ_API_KEY",
        "STANDARD_CUSTOMER_EMAIL",
        "STANDARD_CUSTOMER_PASSWORD",
    }
    assert "--suite pre_submission" in body


def test_order_job_publishes_no_failure_artifacts() -> None:
    body = _jobs()["order_confirmation"]
    for forbidden in ("test-results/artifacts/", "report.html", "detailed-report"):
        assert forbidden not in body, forbidden
    assert "          detailed_report: none\n" in _finish_step(body)
    uploads = {s.split("\n", 1)[0]: s for s in _action_steps(FINISH) if "upload-artifact" in s}
    for name, step in uploads.items():
        if "detailed-report" in step:
            assert "inputs.detailed_report == '" in step, name
            assert "inputs.detailed_report == 'none'" not in step, name
        else:
            assert "inputs.detailed_report" not in step, name
    assert sorted(
        re.search(r"name: (\S+)-\$\{\{ github.job \}\}", s).group(1)  # type: ignore[union-attr]
        for s in uploads.values()
        if "inputs.detailed_report" not in s
    ) == ["junit-metadata", "raw-allure-results"]


def test_detailed_report_scope_per_job() -> None:
    jobs = _jobs()
    expected = {"scheduled_registration": "html", "order_confirmation": "none"}
    for name in TEST_JOBS:
        finish = _finish_step(jobs[name])
        found = re.search(r"^          detailed_report: (\S+)$", finish, re.MULTILINE)
        assert (found.group(1) if found else "full") == expected.get(name, "full"), name
    html = next(s for s in _action_steps(FINISH) if s.startswith("name: Upload HTML report"))
    assert "test-results/artifacts/" not in html
    assert "inputs.detailed_report == 'html'" in html


def test_only_a_confirmed_pre_submission_dispatch_starts_the_order_job() -> None:
    assert "order_confirmation" in _started_jobs(
        "workflow_dispatch", suite="pre_submission", confirm_order=True
    )
    assert "order_confirmation" not in _started_jobs(
        "workflow_dispatch", suite="pre_submission", confirm_order=False
    )


@pytest.mark.parametrize("suite", ["pr_smoke", "nightly", "quarantine", "diagnostic"])
def test_other_dispatches_never_start_the_order_job(suite: str) -> None:
    for confirm in (True, False):
        assert "order_confirmation" not in _started_jobs(
            "workflow_dispatch", suite=suite, confirm_order=confirm
        )


def test_no_other_trigger_starts_the_order_job() -> None:
    for event, schedule in (
        ("pull_request", ""),
        ("push", ""),
        ("schedule", NIGHTLY_CRON),
        ("schedule", REGISTRATION_CRON),
    ):
        started = _started_jobs(event, schedule, "pre_submission", confirm_order=True)
        assert "order_confirmation" not in started, event


def test_no_other_job_runs_the_order_marker() -> None:
    for name, body in _jobs().items():
        if name == "order_confirmation":
            continue
        for match in re.finditer(r'-m "([^"]*)"|-m (\S+)', body):
            expression = match.group(1) or match.group(2)
            assert (
                re.sub(r"not order_confirmation", "", expression).count("order_confirmation") == 0
            ), name


def test_pre_submission_critical_marker_expression_is_unchanged() -> None:
    body = _jobs()["pre_submission-critical"]
    assert '-m "p1 and not quarantine and not registration and not order_confirmation"' in body


def test_publish_needs_the_order_job_but_runs_when_it_is_skipped() -> None:
    body = _jobs()["publish-dashboard"]
    needs = re.search(r"^    needs: \[(.*)\]$", body, re.MULTILINE)
    assert needs
    assert "order_confirmation" in {n.strip() for n in needs.group(1).split(",")}
    # !cancelled() (not success()) keeps publication when the order job is skipped or failed.
    assert "!cancelled()" in body.split("    if: >-\n", 1)[1].split("    runs-on:", 1)[0]
    assert "scripts.merge_dashboard_input" in body
    assert 'cp "work/sanitized/' not in body


def _order_run(tmp_path: Path, outcome: str, failing: bool) -> str:
    case = (
        '<testcase classname="tests.ui.test_order_confirmation" '
        'name="test_dedicated_customer_confirms_order_with_offline_payment">'
        + ('<failure message="https://shop/en/order-confirmation?id_order=1&amp;key=x"/>'
           if failing else "")
        + "</testcase>"
    )  # fmt: skip
    _write(tmp_path / "junit.xml", f"<testsuites><testsuite>{case}</testsuite></testsuites>")
    _write(
        tmp_path / settings.RUN_METADATA_FILE,
        f'{{"suite": "pre_submission", "outcome": "{outcome}"}}',
    )
    env = {
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": "o/r",
        "GITHUB_RUN_ID": "24680",
        "GITHUB_JOB": "order_confirmation",
        "LEAK_GATE_OUTCOME": "success",
    }
    return summary.render(tmp_path, env, "pre_submission")


@pytest.mark.parametrize(
    ("outcome", "failing"), [("failed", True), ("passed", False), ("no_tests_collected", False)]
)
def test_order_summary_is_a_safe_text_only(tmp_path: Path, outcome: str, failing: bool) -> None:
    text = _order_run(tmp_path, outcome, failing)
    assert "run_id: `24680`" in text
    for forbidden in ("test_dedicated", "order-confirmation", "id_order", "http", "#artifacts",
                      "github.com", "/en/"):  # fmt: skip
        assert forbidden not in text, forbidden
    uncertain = (
        "uncertain order state: an order may have been created; "
        "the project author verifies manually"
    )
    assert (uncertain in text) is (outcome != "passed")
    assert ("Order confirmation passed." in text) is (outcome == "passed")


def test_critical_job_summary_is_unchanged_by_the_order_variant(tmp_path: Path) -> None:
    env = {"GITHUB_RUN_ID": "1", "GITHUB_JOB": "pre_submission-critical"}
    assert "uncertain order state" not in summary.render(tmp_path, env, "pre_submission")


# --- dashboard input merge (D1: one pre_submission record per run) ----------------------------


def _sanitized_job(tmp_path: Path, job: str, status: str, started: str, finished: str) -> Path:
    from scripts import sanitize_allure_results as sanitizer

    raw = tmp_path / "raw" / job
    metadata = {
        "suite": "pre_submission",
        "environment_id": "training",
        "trigger": "workflow_dispatch",
        "run_url": "https://github.com/o/r/actions/runs/24680",
        "pipeline_started_at": started,
        "pipeline_finished_at": finished,
    }
    _write(raw / settings.RUN_METADATA_FILE, json.dumps(metadata))
    result = {
        "name": f"test_{job.replace('-', '_')}",
        "status": status,
        "historyId": f"h-{job}",
        "start": 1,
        "stop": 2,
        "labels": [{"name": "tag", "value": "p1"}],
    }
    _write(raw / "a-result.json", json.dumps(result))
    sanitized = tmp_path / "sanitized" / job
    assert sanitizer.main(["--input", str(raw), "--output", str(sanitized)]) == 0
    return sanitized


def _merged_record(tmp_path: Path, jobs: list[tuple[str, str, str, str]]) -> dict[str, object]:
    from scripts import build_dashboard_metrics as metrics
    from scripts import merge_dashboard_input as merge

    target = tmp_path / "dashboard-input" / "pre_submission"
    for job, status, started, finished in jobs:
        sanitized = _sanitized_job(tmp_path, job, status, started, finished)
        assert merge.main(["--input", str(sanitized), "--output", str(target)]) == 0
    suites = metrics.load_suite_results(tmp_path / "dashboard-input")
    assert list(suites) == ["pre_submission"]
    return metrics.pipeline_record("pre_submission", suites["pre_submission"], "1")


def test_both_pre_submission_jobs_form_one_combined_record(tmp_path: Path) -> None:
    record = _merged_record(
        tmp_path,
        [
            ("pre_submission-critical", "passed", "2026-12-01T10:00:00Z", "2026-12-01T10:20:00Z"),
            ("order_confirmation", "failed", "2026-12-01T10:21:00Z", "2026-12-01T10:30:00Z"),
        ],
    )
    target = tmp_path / "dashboard-input" / "pre_submission"
    assert sorted(p.name for p in target.iterdir()) == [
        "order_confirmation-0000-result.json",
        "pre_submission-critical-0000-result.json",
    ]
    assert (record["tests"], record["failed"], record["status"]) == (2, 1, "failed")
    assert record["pipeline_started_at"] == "2026-12-01T10:00:00Z"
    assert record["pipeline_finished_at"] == "2026-12-01T10:30:00Z"
    assert record["ci_run"] == "https://github.com/o/r/actions/runs/24680/attempts/1"


def test_a_skipped_order_job_still_gives_the_pre_submission_record(tmp_path: Path) -> None:
    record = _merged_record(
        tmp_path,
        [("pre_submission-critical", "failed", "2026-12-01T10:00:00Z", "2026-12-01T10:20:00Z")],
    )
    assert (record["tests"], record["failed"], record["status"]) == (1, 1, "failed")


def test_merge_refuses_to_overwrite_and_copies_nothing(tmp_path: Path) -> None:
    from scripts import merge_dashboard_input as merge

    source = tmp_path / "src"
    target = tmp_path / "dst"
    _write(source / "job-0000-result.json", "{}")
    _write(source / "job-0001-result.json", "{}")
    _write(target / "job-0001-result.json", '{"kept": true}')
    with pytest.raises(merge.MergeError):
        merge.merge_job_results(source, target)
    assert sorted(p.name for p in target.iterdir()) == ["job-0001-result.json"]
    assert (target / "job-0001-result.json").read_text(encoding="utf-8") == '{"kept": true}'
    assert merge.main(["--input", str(source), "--output", str(target)]) == 1


def test_merge_of_a_missing_job_folder_fails(tmp_path: Path) -> None:
    from scripts import merge_dashboard_input as merge

    assert merge.main(["--input", str(tmp_path / "none"), "--output", str(tmp_path / "x")]) == 1
