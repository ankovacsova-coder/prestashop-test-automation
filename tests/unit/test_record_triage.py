"""record-triage (R-EVID-01, R-EVID-03) against a fake, network-free GitHub API."""

import io
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from scripts import record_triage as rt
from support.triage import TriageError, triage_deadline, validate_record

FAILED_ID = "tests.ui.test_checkout::test_guest[chromium]"
NOW = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


def _junit(*failed: str, passed: str = "tests.ui.test_a::test_ok[chromium]") -> str:
    cases = [f'<testcase classname="{passed.split("::")[0]}" name="{passed.split("::")[1]}"/>']
    for test in failed:
        classname, name = test.split("::")
        cases.append(
            f'<testcase classname="{classname}" name="{name}"><failure message="x"/></testcase>'
        )
    return f"<testsuites><testsuite>{''.join(cases)}</testsuite></testsuites>"


def _zip(junit: str | None, metadata: dict[str, Any] | None, nested: bool = True) -> bytes:
    buffer = io.BytesIO()
    prefix = "test-results/" if nested else ""
    with zipfile.ZipFile(buffer, "w") as archive:
        if junit is not None:
            archive.writestr(f"{prefix}junit.xml", junit)
        if metadata is not None:
            archive.writestr(f"{prefix}run-metadata.json", json.dumps(metadata))
    return buffer.getvalue()


def _meta(attempt: int | None = 1, outcome: str = "failed") -> dict[str, Any]:
    return {
        "run_id": "100",
        "run_attempt": attempt,
        "job": "nightly-ui",
        "finished_at": "2026-12-01T01:30:00Z",
        "outcome": outcome,
    }


def _job(name: str, tests: str | None = "failure", job_id: int = 7) -> dict[str, Any]:
    steps = [{"name": "Leak gate", "conclusion": "success"}]
    if tests is not None:
        steps.insert(0, {"name": "Run tests", "conclusion": tests})
    return {"name": name, "id": job_id, "steps": steps}


class FakeApi:
    def __init__(
        self,
        jobs: list[dict[str, Any]],
        artifacts: dict[str, bytes] | None = None,
        logs: dict[int, str] | None = None,
        latest: int = 1,
    ) -> None:
        self.jobs, self.artifacts, self.logs, self.latest = (
            jobs,
            artifacts or {},
            logs or {},
            latest,
        )
        self.paths: list[str] = []

    def json(self, path: str) -> Any:
        self.paths.append(path)
        if path == "/actions/runs/100":
            return {"run_attempt": self.latest}
        if "/jobs" in path:
            return {"jobs": self.jobs}
        if path.endswith("/artifacts?per_page=100"):
            names = list(self.artifacts)
            return {"artifacts": [{"name": n, "id": i} for i, n in enumerate(names)]}
        raise rt.ApiError("HTTP 404")

    def raw(self, path: str) -> bytes:
        self.paths.append(path)
        if path.startswith("/actions/artifacts/"):
            return list(self.artifacts.values())[int(path.split("/")[3])]
        if path.startswith("/actions/jobs/"):
            job_id = int(path.split("/")[3])
            if job_id in self.logs:
                return self.logs[job_id].encode()
        raise rt.ApiError("HTTP 410")


def _api(**kwargs: Any) -> FakeApi:
    artifact = _zip(_junit(FAILED_ID), _meta())
    defaults: dict[str, Any] = {
        "jobs": [_job("nightly-ui"), _job("nightly-api", "success", 8), _job("diagnostic")],
        "artifacts": {"junit-metadata-nightly-ui": artifact},
    }
    defaults.update(kwargs)
    return FakeApi(**defaults)


def test_list_reports_failed_ids_steps_and_t0() -> None:
    events = rt.list_events(_api(), "100")
    by_job = {job.job: job for job in events.jobs}
    assert set(by_job) == {"nightly-ui", "nightly-api"}
    ui = by_job["nightly-ui"]
    assert (ui.status, ui.failed, ui.t0, ui.source) == (
        rt.FAILED_TESTS,
        [FAILED_ID],
        "2026-12-01T01:30:00Z",
        "artifact",
    )
    assert (ui.tests_step, ui.leak_gate_step) == ("failure", "success")
    assert by_job["nightly-api"].status == rt.NO_TEST_FAILURES
    text = rt.render_events(events)
    assert FAILED_ID in text
    assert "| nightly-api | no test failures |" in text


def test_artifact_at_the_root_is_read() -> None:
    api = _api(artifacts={"junit-metadata-nightly-ui": _zip(_junit(FAILED_ID), _meta(), False)})
    assert rt.list_events(api, "100").jobs[0].failed == [FAILED_ID]


def test_skipped_tests_step_means_tests_did_not_run() -> None:
    api = _api(jobs=[_job("nightly-ui", "skipped")], artifacts={})
    assert rt.list_events(api, "100").jobs[0].status == rt.TESTS_NOT_RUN


@pytest.mark.parametrize("attempt", [2, None], ids=["other", "missing"])
def test_artifact_of_another_attempt_cannot_be_verified(attempt: int | None) -> None:
    api = _api(artifacts={"junit-metadata-nightly-ui": _zip(_junit(FAILED_ID), _meta(attempt))})
    job = rt.list_events(api, "100").jobs[0]
    assert job.status == rt.CANNOT_VERIFY
    assert job.failed == []
    assert FAILED_ID not in rt.render_events(rt.RunEvents("100", 1, [job]))


def test_unsafe_failed_id_is_never_printed() -> None:
    unsafe = "tests.ui.test_x::test_postcode[11000]"
    api = _api(artifacts={"junit-metadata-nightly-ui": _zip(_junit(unsafe), _meta())})
    events = rt.list_events(api, "100")
    assert events.jobs[0].status == rt.CANNOT_VERIFY
    assert "11000" not in rt.render_events(events)


def test_pytest_failure_outside_a_test_cannot_be_verified() -> None:
    api = _api(artifacts={"junit-metadata-nightly-ui": _zip(_junit(), _meta())})
    assert rt.list_events(api, "100").jobs[0].status == rt.CANNOT_VERIFY


LOG = (
    "2026-12-01T01:29:00.0Z ===== short test summary info =====\n"
    "2026-12-01T01:29:00.1Z FAILED tests/ui/test_checkout.py::test_guest[chromium] - Timeout\n"
)


def test_log_fallback_gives_ids_without_t0() -> None:
    api = _api(artifacts={}, logs={7: LOG})
    job = rt.list_events(api, "100").jobs[0]
    assert (job.status, job.failed, job.t0, job.source) == (
        rt.FAILED_TESTS,
        [FAILED_ID],
        None,
        "log",
    )


@pytest.mark.parametrize(
    "log",
    [
        "no summary at all\n",
        LOG + LOG,
        LOG + "R-RETRY-03 infrastructure retry\n",
        "===== short test summary info =====\nFAILED tests/ui/test_x.py::test_p[a@b.cz]\n",
    ],
    ids=["missing", "two-summaries", "retried", "unsafe"],
)
def test_ambiguous_log_cannot_be_verified(log: str) -> None:
    job = rt.list_events(_api(artifacts={}, logs={7: log}), "100").jobs[0]
    assert job.status == rt.CANNOT_VERIFY
    assert job.failed == []


def test_missing_log_cannot_be_verified_and_is_never_passed() -> None:
    job = rt.list_events(_api(artifacts={}), "100").jobs[0]
    assert job.status == rt.CANNOT_VERIFY


def test_unknown_attempt_is_refused() -> None:
    with pytest.raises(TriageError):
        rt.list_events(_api(), "100", 2)


def _record_args(tmp_path: Path, *extra: str) -> list[str]:
    return [
        "record", "--run-id", "100", "--run-attempt", "1", "--job", "nightly-ui",
        "--junit-id", FAILED_ID, "--category", "application", "--flaky-state", "not_flaky",
        "--false-signal", "not_false", "--evidence", str(tmp_path / "triage-records.jsonl"),
        *extra,
    ]  # fmt: skip


def test_record_appends_one_valid_line_and_rejects_a_duplicate(tmp_path: Path) -> None:
    evidence = tmp_path / "triage-records.jsonl"
    args = _record_args(tmp_path, "--decided-at", "2026-12-01T08:00:00Z")
    assert rt.main(args, api=_api(), now=NOW) == 0
    record = json.loads(evidence.read_text(encoding="utf-8"))
    assert record == {
        "run_id": "100", "run_attempt": 1, "job": "nightly-ui", "suite": "nightly",
        "junit_id": FAILED_ID, "category": "application", "flaky_state": "not_flaky",
        "false_signal": "not_false", "decided_at": "2026-12-01T08:00:00Z",
        "recorded_at": "2026-12-02T09:00:00Z", "t0": "2026-12-01T01:30:00Z", "backfill": False,
    }  # fmt: skip
    assert rt.main(args, api=_api(), now=NOW) == 1
    assert len(evidence.read_text(encoding="utf-8").splitlines()) == 1


@pytest.mark.parametrize(
    "extra",
    [
        ("--junit-id", "tests.ui.test_a::test_ok[chromium]"),
        ("--decided-at", "2026-12-03T08:00:00Z"),
        ("--decided-at", "2026-11-30T08:00:00Z"),
        ("--decided-at", "yesterday"),
    ],
    ids=["not-failed", "after-recorded", "before-t0", "format"],
)
def test_record_is_refused(tmp_path: Path, extra: tuple[str, str]) -> None:
    assert rt.main([*_record_args(tmp_path), *extra], api=_api(), now=NOW) == 1
    assert not (tmp_path / "triage-records.jsonl").exists()


def test_record_requires_the_attempt(tmp_path: Path) -> None:
    args = _record_args(tmp_path)
    args.remove("--run-attempt")
    args.remove("1")
    with pytest.raises(SystemExit):
        rt.main(args, api=_api(), now=NOW)


def test_log_only_event_can_only_be_a_backfill(tmp_path: Path) -> None:
    api = _api(artifacts={}, logs={7: LOG})
    assert rt.main(_record_args(tmp_path), api=api, now=NOW) == 1
    assert rt.main(_record_args(tmp_path, "--backfill"), api=api, now=NOW) == 0
    record = json.loads((tmp_path / "triage-records.jsonl").read_text(encoding="utf-8"))
    assert (record["t0"], record["backfill"]) == (None, True)


def test_record_validation_rejects_unknown_fields_and_leaks() -> None:
    base = {
        "run_id": "1", "run_attempt": 1, "job": "pr_smoke", "suite": "pr_smoke",
        "junit_id": FAILED_ID, "category": "test", "flaky_state": "unknown",
        "false_signal": "unknown", "decided_at": None, "recorded_at": "2026-12-02T09:00:00Z",
        "t0": "2026-12-01T01:30:00Z", "backfill": False,
    }  # fmt: skip
    assert validate_record(base) == base
    for bad in (
        {**base, "note": "free text"},
        {**base, "suite": "nightly"},
        {**base, "category": "regression"},
        {**base, "run_attempt": None},
        {**base, "junit_id": "tests.ui.t::x[jan@example.com]"},
    ):
        with pytest.raises(TriageError):
            validate_record(bad)


@pytest.mark.parametrize(
    ("t0", "deadline"),
    [
        ("2026-12-01T01:30:00Z", "2026-12-02T22:59:59Z"),  # Tue -> Wed, CET
        ("2026-12-04T10:00:00Z", "2026-12-07T22:59:59Z"),  # Fri -> Mon
        ("2026-12-05T22:30:00Z", "2026-12-07T22:59:59Z"),  # Sat 23:30 local -> Mon
        ("2026-12-06T23:30:00Z", "2026-12-08T22:59:59Z"),  # Mon 00:30 local -> Tue
        ("2026-07-01T10:00:00Z", "2026-07-02T21:59:59Z"),  # CEST
        ("2026-10-23T10:00:00Z", "2026-10-26T22:59:59Z"),  # Fri before the switch -> Mon, CET
    ],
)
def test_triage_deadline_is_the_end_of_the_next_working_day_in_prague(
    t0: str, deadline: str
) -> None:
    moment = datetime.strptime(t0, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    assert triage_deadline(moment).strftime("%Y-%m-%dT%H:%M:%SZ") == deadline
