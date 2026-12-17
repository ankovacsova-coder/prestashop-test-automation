"""Structure of the record-triage workflow and its contract with tests.yml (R-EVID-01, 4.7)."""

import re

from config.settings import PROJECT_ROOT
from scripts.record_triage import LEAK_GATE_STEP, TESTS_STEP
from support.triage import CATEGORIES, FALSE_SIGNALS, FLAKY_STATES, JOB_SUITES

WORKFLOWS = PROJECT_ROOT / ".github" / "workflows"
RAW = (WORKFLOWS / "record-triage.yml").read_text(encoding="utf-8")
TEXT = "\n".join(line for line in RAW.splitlines() if not line.lstrip().startswith("#")) + "\n"


def _jobs() -> dict[str, str]:
    body = TEXT.split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([A-Za-z0-9_-]+):\n", body, flags=re.MULTILINE)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}


def _steps(body: str) -> list[str]:
    return body.split("\n      - ")[1:]


def _options(name: str) -> list[str]:
    block = TEXT.split(f"\n      {name}:\n", 1)[1]
    block = re.split(r"\n      \w+:\n", block, maxsplit=1)[0]
    inline = re.search(r"options: \[(.*)\]", block)
    if inline:
        return [o.strip() for o in inline.group(1).split(",")]
    return re.findall(r"^          - (\S+)$", block, re.MULTILINE)


def test_only_manual_trigger_and_no_default_permissions() -> None:
    header = TEXT.split("\njobs:\n", 1)[0]
    assert re.search(r"^on:\n  workflow_dispatch:\n", header, re.MULTILINE)
    assert "pull_request" not in TEXT
    assert "schedule:" not in header
    assert re.search(r"^permissions: \{\}$", header, re.MULTILINE)


def test_job_permissions_are_minimal() -> None:
    jobs = _jobs()
    assert set(jobs) == {"list", "record"}
    assert "    permissions:\n      contents: read\n      actions: read\n" in jobs["list"]
    assert "    permissions:\n      contents: write\n      actions: read\n" in jobs["record"]
    assert (
        "    concurrency:\n      group: evidence\n      cancel-in-progress: false\n"
        in (jobs["record"])
    )


def test_inputs_never_reach_a_shell_by_interpolation() -> None:
    for job, body in _jobs().items():
        for step in _steps(body):
            run = step.split("run:", 1)[1] if "run:" in step else ""
            assert "${{" not in run, f"{job}: expression inside run"


def test_choices_match_the_triage_schema() -> None:
    assert sorted(_options("job")) == sorted(JOB_SUITES)
    assert _options("category") == list(CATEGORIES)
    assert _options("flaky_state") == list(FLAKY_STATES)
    assert _options("false_signal") == list(FALSE_SIGNALS)


def test_write_token_only_in_the_push_step_with_a_lease() -> None:
    record = _jobs()["record"]
    assert "persist-credentials: false" in record
    steps = _steps(record)
    pushers = [s for s in steps if "git -C evidence-site push" in s]
    assert len(pushers) == 1
    assert '--force-with-lease="evidence:${LEASE}"' in pushers[0]
    assert "secrets.GITHUB_TOKEN" in pushers[0]
    for step in steps:
        if "GITHUB_TOKEN" in step and step != pushers[0]:
            assert "scripts.record_triage" in step
            assert "git " not in step.split("run:", 1)[1]
    assert "secrets." not in TEXT.replace("secrets.GITHUB_TOKEN", "")


def test_every_action_is_pinned_to_a_full_sha() -> None:
    uses = re.findall(r"^\s*(?:- )?uses:\s*(\S+)", TEXT, re.MULTILINE)
    assert uses
    for reference in uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", reference), reference


def test_tests_workflow_keeps_the_step_names_triage_reads() -> None:
    tests = (WORKFLOWS / "tests.yml").read_text(encoding="utf-8")
    for job in JOB_SUITES:
        body = re.split(r"\n  [A-Za-z0-9_-]+:\n", tests.split(f"\n  {job}:\n", 1)[1])[0]
        assert f"name: {TESTS_STEP}\n" in body, job
        assert f"name: {LEAK_GATE_STEP}\n" in body, job
