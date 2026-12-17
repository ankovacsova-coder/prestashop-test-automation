"""Dashboard metrics: feedback time, stability, triage metrics (6.3, R-EVID-04)."""

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from config.reporting_policy import PR_SMOKE_FEEDBACK_TARGET_MINUTES
from scripts.build_dashboard_metrics import (
    EVIDENCE_UNAVAILABLE,
    FAILURE_EVENTS_FILE,
    INSUFFICIENT,
    MAINTENANCE_INVALID,
    NO_MAINTENANCE,
    MetricsError,
    build,
    failure_events,
    feedback_time,
    main,
    maintenance_metrics,
    pipeline_record,
    stability_metrics,
    upsert_failure_events,
    upsert_pipeline_record,
)

NOW = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
RUN_URL = "https://github.com/o/r/actions/runs/555"


def _result(
    status: str = "passed",
    start: str = "2026-07-01T10:00:00Z",
    finish: str = "2026-07-01T10:07:30Z",
    run_url: str | None = RUN_URL,
) -> dict[str, Any]:
    params = {
        "pipeline_started_at": start,
        "pipeline_finished_at": finish,
        "trigger": "pull_request",
        "test_sha": "abc123",
    }
    return {
        "name": "test_x",
        "status": status,
        "parameters": [{"name": k, "value": v, "excluded": True} for k, v in params.items()],
        "links": [{"name": "CI run", "type": "link", "url": run_url}] if run_url else [],
    }


def _write_input(root: Path, suite: str, results: list[dict[str, Any]]) -> Path:
    folder = root / "dashboard-input" / suite
    folder.mkdir(parents=True, exist_ok=True)
    for index, result in enumerate(results):
        (folder / f"job-{index:04d}-result.json").write_text(json.dumps(result))
    return root / "dashboard-input"


def _history_entry(
    timestamp: int, statuses: dict[str, str], retries: int = 0, ids: dict[str, str] | None = None
) -> dict[str, Any]:
    return {
        "uuid": f"run-{timestamp}",
        "timestamp": timestamp,
        "testResults": {
            f"{test_id}.d41d8cd98f00b204e9800998ecf8427e": {
                "id": (ids or {}).get(test_id, f"item-{test_id}"),
                "name": f"test_{test_id}",
                "status": status,
                "retries": [{"status": "failed"}] * retries,
            }
            for test_id, status in statuses.items()
        },
    }


def test_multi_job_suite_uses_earliest_start_and_latest_finish() -> None:
    record = pipeline_record(
        "nightly",
        [
            _result(start="2026-07-01T01:00:00Z", finish="2026-07-01T01:20:00Z"),
            _result("failed", start="2026-07-01T01:02:00Z", finish="2026-07-01T01:30:00Z"),
        ],
        "2",
    )

    assert record == {
        "suite": "nightly",
        "ci_run": f"{RUN_URL}/attempts/2",
        "trigger": "pull_request",
        "test_sha": "abc123",
        "pipeline_started_at": "2026-07-01T01:00:00Z",
        "pipeline_finished_at": "2026-07-01T01:30:00Z",
        "pipeline_duration_seconds": 1800.0,
        "status": "failed",
        "tests": 2,
        "failed": 1,
    }


@pytest.mark.parametrize(
    "results",
    [
        [_result(start="")],
        [_result(start="2026-07-01 10:00")],
        [_result(run_url="https://github.com/o/r/actions/runs/1?x=1")],
        [_result(), _result(run_url="https://github.com/o/r/actions/runs/2")],
    ],
)
def test_invalid_pipeline_inputs_fail(results: list[dict[str, Any]]) -> None:
    with pytest.raises(MetricsError):
        pipeline_record("pr_smoke", results, "1")


def test_rerun_of_the_same_attempt_upserts(tmp_path: Path) -> None:
    path = tmp_path / "pipeline-runs.jsonl"
    first = pipeline_record("pr_smoke", [_result()], "1")
    upsert_pipeline_record(path, first)
    upsert_pipeline_record(path, {**first, "status": "failed"})
    records = upsert_pipeline_record(path, pipeline_record("pr_smoke", [_result()], "2"))

    assert [(r["ci_run"], r["status"]) for r in records] == [
        (f"{RUN_URL}/attempts/1", "failed"),
        (f"{RUN_URL}/attempts/2", "passed"),
    ]
    assert len(path.read_text(encoding="utf-8").splitlines()) == 2


def test_feedback_time_aggregates_and_thresholds() -> None:
    records = [
        {"pipeline_duration_seconds": s, "pipeline_finished_at": f"t{i}", "status": "passed"}
        for i, s in enumerate([300.0, 660.0, 960.0])
    ]

    result = feedback_time(records)

    assert result["target_minutes"] == PR_SMOKE_FEEDBACK_TARGET_MINUTES
    assert result["red_minutes"] == 15
    assert (result["runs"], result["last_minutes"], result["median_minutes"]) == (3, 16.0, 11.0)
    assert (result["max_minutes"], result["over_target"], result["over_red_limit"]) == (16.0, 2, 1)
    assert [t["minutes"] for t in result["trend"]] == [5.0, 11.0, 16.0]


def test_feedback_time_without_runs_invents_nothing() -> None:
    result = feedback_time([])

    assert result["runs"] == 0
    assert "median_minutes" not in result


def test_stability_counts_status_retries_and_changes_per_stable_id() -> None:
    history = [
        _history_entry(3, {"a": "passed", "b": "passed"}),
        _history_entry(1, {"a": "passed", "b": "passed"}),
        _history_entry(2, {"a": "failed", "b": "passed"}, retries=1),
    ]

    result = stability_metrics(history)

    assert (result["runs"], result["executions"], result["non_passed_executions"]) == (3, 6, 1)
    first = result["tests"][0]
    assert first["test_id"] == "a"
    assert first["statuses"] == {"passed": 2, "failed": 1}
    assert (first["executions_with_retries"], first["retries"]) == (1, 1)
    assert first["status_changes"] == 2
    assert first["last_status"] == "passed"


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        (
            {"fullName": "tests.ui.test_cart#test_add", "name": "test_add"},
            "tests.ui.test_cart#test_add",
        ),
        ({"fullName": "", "name": "test_add"}, "test_add"),
        ({"name": "test_add"}, "test_add"),
        ({"fullName": None, "name": 5}, ""),
    ],
)
def test_stability_shows_the_readable_name_next_to_the_stable_id(
    fields: dict[str, Any], expected: str
) -> None:
    entry = _history_entry(1, {"a": "passed"})
    result = next(iter(entry["testResults"].values()))
    del result["name"]
    result.update(fields)

    row = stability_metrics([entry])["tests"][0]

    assert (row["test_id"], row["name"]) == ("a", expected)


def test_stability_keeps_the_latest_non_empty_name() -> None:
    old = _history_entry(1, {"a": "passed"})
    new = _history_entry(2, {"a": "passed"})
    next(iter(old["testResults"].values()))["fullName"] = "tests.api.test_old#test_a"
    next(iter(new["testResults"].values()))["fullName"] = "tests.api.test_new#test_a"
    blank = _history_entry(3, {"a": "passed"})
    next(iter(blank["testResults"].values()))["name"] = ""

    assert stability_metrics([blank, new, old])["tests"][0]["name"] == "tests.api.test_new#test_a"


def test_metrics_page_lists_id_and_escaped_full_name_in_one_row(tmp_path: Path) -> None:
    site = tmp_path / "site"
    history = site / "dashboard-history" / "nightly"
    history.mkdir(parents=True)
    entry = _history_entry(1, {"a": "passed"})
    next(iter(entry["testResults"].values()))["fullName"] = "tests.ui.test_cart#test_<b>&"
    (history / "history.jsonl").write_text(json.dumps(entry) + "\n", encoding="utf-8")

    build(site, tmp_path / "none", None, NOW)

    page = (site / "metrics.html").read_text(encoding="utf-8")
    assert "<th>Stable test ID</th><th>Test name</th>" in page
    assert "<tr><td>a</td><td>tests.ui.test_cart#test_&lt;b&gt;&amp;</td>" in page


def test_build_writes_outputs_and_triage_metrics_without_evidence(tmp_path: Path) -> None:
    site = tmp_path / "site"
    history = site / "dashboard-history" / "pr_smoke"
    history.mkdir(parents=True)
    (history / "history.jsonl").write_text(
        json.dumps(_history_entry(1, {"a": "failed"})) + "\n", encoding="utf-8"
    )
    (site / "reports" / "pr_smoke").mkdir(parents=True)
    input_dir = _write_input(tmp_path, "pr_smoke", [_result("failed")])
    (input_dir / "quarantine").mkdir()

    metrics = build(site, input_dir, "1", NOW, maintenance=tmp_path / "missing.jsonl")

    assert metrics["pr_smoke_feedback_time"]["last_minutes"] == 7.5
    for name in ("confirmed_false_failure_rate", "application_failures", "failure_analysis_time"):
        assert metrics[name]["status"] == EVIDENCE_UNAVAILABLE, name
    assert metrics["maintenance"] == {"status": NO_MAINTENANCE, "months": []}
    completeness = metrics["triage_completeness"]
    late = completeness["untriaged_failures_older_than_one_working_day"]
    assert late["status"] == EVIDENCE_UNAVAILABLE
    assert completeness["failed_tests_awaiting_analysis_in_this_run"] == {"pr_smoke": 1}
    assert completeness["failed_tests_without_event_identity_in_this_run"] == {"pr_smoke": 1}
    assert metrics["evidence"] == {"state": "unavailable"}
    assert not (site / "dashboard-history" / "quarantine").exists()
    assert not (history / FAILURE_EVENTS_FILE).exists()
    assert json.loads((site / "dashboard-metrics.json").read_text(encoding="utf-8")) == metrics
    page = (site / "metrics.html").read_text(encoding="utf-8")
    assert "PR smoke feedback time" in page
    assert "Test stability" in page
    assert EVIDENCE_UNAVAILABLE in page
    assert 'href="reports/pr_smoke/index.html"' in (site / "index.html").read_text(encoding="utf-8")


# --- triage metrics (R-EVID-04) ----------------------------------------------------------------

JUNIT = "tests.ui.test_cart::test_add[chromium]"
T0 = "2026-07-01T10:07:30Z"  # Wednesday; deadline Thursday 23:59:59 Europe/Prague


def _failure(
    junit_id: str | None = JUNIT,
    attempt: str = "1",
    status: str = "failed",
    priority: str = "p1",
    uuid: str = "f00-0",
) -> dict[str, Any]:
    result = _result(status, finish=T0)
    result["uuid"] = uuid
    result["parameters"] += [
        {"name": "run_id", "value": "555", "excluded": True},
        {"name": "run_attempt", "value": attempt, "excluded": True},
    ]
    result["labels"] = [{"name": "tag", "value": priority}, {"name": "job", "value": "nightly-ui"}]
    if junit_id:
        result["labels"].append({"name": "junit_id", "value": junit_id})
    return result


def _record(**changes: Any) -> dict[str, Any]:
    record = {
        "run_id": "555",
        "run_attempt": 1,
        "job": "nightly-ui",
        "suite": "nightly",
        "junit_id": JUNIT,
        "category": "test",
        "flaky_state": "unknown",
        "false_signal": "unknown",
        "decided_at": "2026-07-01T12:07:30Z",
        "recorded_at": "2026-07-02T08:00:00Z",
        "t0": T0,
        "backfill": False,
    }
    return {**record, **changes}


def _evidence(tmp_path: Path, *records: dict[str, Any]) -> Path:
    path = tmp_path / "evidence" / "triage-records.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return path


def _publish(
    tmp_path: Path, results: list[dict[str, Any]], now: datetime, **evidence: Any
) -> dict[str, Any]:
    input_dir = tmp_path / f"input-{now:%d%H%M}"
    folder = input_dir / "nightly"
    folder.mkdir(parents=True, exist_ok=True)
    for index, result in enumerate(results):
        (folder / f"j-{index}-result.json").write_text(json.dumps(result), encoding="utf-8")
    return build(tmp_path / "site", input_dir, "1", now, **evidence)


def _generate_history(
    tmp_path: Path, moment: datetime, executions: int = 50, failed: Sequence[str] = ("f00-0",)
) -> str:
    """Stand-in for `allure generate`: append one nightly history entry; returns its uuid.

    `failed` are result uuids whose executions failed; Allure stores them as md5(uuid).
    """
    folder = tmp_path / "site" / "dashboard-history" / "nightly"
    folder.mkdir(parents=True, exist_ok=True)
    statuses = {str(i): "passed" for i in range(executions - len(failed))}
    statuses |= {f"failed-{i}": "failed" for i in range(len(failed))}
    ids = {f"failed-{i}": _md5(uuid) for i, uuid in enumerate(failed)}
    entry = _history_entry(int(moment.timestamp() * 1000), statuses, ids=ids)
    with (folder / "history.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")
    return str(entry["uuid"])


def _md5(value: str) -> str:
    return hashlib.md5(value.encode("utf-8"), usedforsecurity=False).hexdigest()


def test_failure_events_keep_identity_and_never_guess_the_attempt() -> None:
    events, without = failure_events(
        "nightly",
        [_failure(), _failure(attempt=""), _failure(junit_id=None), _failure(status="passed")],
    )

    assert without == 2
    assert events == [
        {
            "result_id": _md5("f00-0"),
            "run_id": "555",
            "run_attempt": 1,
            "job": "nightly-ui",
            "junit_id": JUNIT,
            "suite": "nightly",
            "t0": T0,
            "status": "failed",
            "priority": "p1",
        }
    ]


def test_failure_events_upsert_by_event_key(tmp_path: Path) -> None:
    path = tmp_path / FAILURE_EVENTS_FILE
    events, _ = failure_events("nightly", [_failure()])
    upsert_failure_events(path, events)
    upsert_failure_events(path, [{**events[0], "status": "broken"}])

    assert [json.loads(line)["status"] for line in path.read_text().splitlines()] == ["broken"]


def test_empty_evidence_gives_insufficient_data_and_a_legitimate_late_count(
    tmp_path: Path,
) -> None:
    metrics = _publish(tmp_path, [_failure()], NOW, evidence_state="empty")

    assert metrics["evidence"] == {"state": "empty", "records": 0, "unmatched_records": 0}
    for name in ("confirmed_false_failure_rate", "application_failures", "failure_analysis_time"):
        assert metrics[name]["status"] == INSUFFICIENT, name
    late = metrics["triage_completeness"]["untriaged_failures_older_than_one_working_day"]
    assert (late["status"], late["late"], late["within_deadline"]) == ("ok", 0, 1)
    page = (tmp_path / "site" / "metrics.html").read_text(encoding="utf-8")
    assert INSUFFICIENT in page
    assert "0 (none)" in page


def test_two_publications_pair_a_failure_with_its_later_triage_record(tmp_path: Path) -> None:
    _generate_history(tmp_path, NOW)
    _publish(tmp_path, [_failure()], NOW, evidence_state="empty")
    later = NOW + timedelta(days=3)  # Saturday: the Thursday deadline has passed

    without_record = _publish(tmp_path, [], later, evidence_state="empty")
    evidence = _evidence(tmp_path, _record())
    paired = _publish(tmp_path, [], later, evidence=evidence, evidence_state="loaded")

    late_before = without_record["triage_completeness"][
        "untriaged_failures_older_than_one_working_day"
    ]
    late_after = paired["triage_completeness"]["untriaged_failures_older_than_one_working_day"]
    assert (late_before["late"], late_after["late"], late_after["triaged"]) == (1, 0, 1)
    assert paired["evidence"] == {"state": "loaded", "records": 1, "unmatched_records": 0}
    assert paired["failure_analysis_time"]["median_minutes"] == 120.0
    application = paired["application_failures"]
    assert (application["status"], application["classified"], application["application"]) == (
        "ok",
        1,
        0,
    )
    # A `test` record with an unknown false signal changes neither the false-failure rate nor
    # the application count.
    assert paired["confirmed_false_failure_rate"]["status"] == INSUFFICIENT
    assert paired["confirmed_false_failure_rate"]["unknown"] == 1
    page = (tmp_path / "site" / "metrics.html").read_text(encoding="utf-8")
    assert JUNIT not in page
    assert "555" not in (tmp_path / "site" / "dashboard-metrics.json").read_text(encoding="utf-8")


def test_application_and_confirmed_false_signals_are_counted(tmp_path: Path) -> None:
    _generate_history(tmp_path, NOW, failed=("f00-0", "f01-1"))
    second = "tests.ui.test_cart::test_remove[chromium]"
    evidence = _evidence(
        tmp_path,
        _record(category="application", false_signal="not_false"),
        _record(junit_id=second, false_signal="confirmed", decided_at=None),
    )

    metrics = _publish(
        tmp_path,
        [_failure(), _failure(junit_id=second, priority="p2", uuid="f01-1")],
        NOW + timedelta(days=1),
        evidence=evidence,
        evidence_state="loaded",
    )

    rate = metrics["confirmed_false_failure_rate"]
    assert (rate["status"], rate["confirmed"], rate["assessed"], rate["executions"]) == (
        "ok",
        1,
        2,
        50,
    )
    assert rate["rate_percent"] == 2.0
    application = metrics["application_failures"]
    assert (application["application"], application["by_priority"]) == (1, {"p1": 1})
    assert metrics["failure_analysis_time"]["without_time"] == 1


def test_unmatched_records_are_only_an_aggregate_but_backfill_counts(tmp_path: Path) -> None:
    evidence = _evidence(
        tmp_path, _record(run_id="999"), _record(run_id="998", backfill=True, t0=None)
    )

    metrics = _publish(
        tmp_path, [], NOW + timedelta(days=1), evidence=evidence, evidence_state="loaded"
    )

    assert metrics["evidence"]["unmatched_records"] == 1
    assert metrics["application_failures"]["classified"] == 1
    assert metrics["failure_analysis_time"]["with_time"] == 0
    assert metrics["failure_analysis_time"]["without_time"] == 1
    late = metrics["triage_completeness"]["untriaged_failures_older_than_one_working_day"]
    assert late["failure_events"] == 0
    assert late["status"] == INSUFFICIENT


def test_late_count_needs_assessable_events_even_with_history(tmp_path: Path) -> None:
    _generate_history(tmp_path, NOW)

    metrics = _publish(
        tmp_path, [_failure(attempt=""), _failure(junit_id=None)], NOW, evidence_state="empty"
    )

    late = metrics["triage_completeness"]["untriaged_failures_older_than_one_working_day"]
    assert (late["status"], late["failure_events"]) == (INSUFFICIENT, 0)
    assert metrics["triage_completeness"]["failed_tests_without_event_identity_in_this_run"] == {
        "nightly": 2
    }
    assert "0 (none)" not in (tmp_path / "site" / "metrics.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("t0", [T0, None], ids=["with-t0", "without-t0"])
def test_backfill_outside_the_history_does_not_change_the_false_failure_rate(
    tmp_path: Path, t0: str | None
) -> None:
    _generate_history(tmp_path, NOW)
    evidence = _evidence(
        tmp_path,
        _record(false_signal="confirmed"),
        _record(run_id="777", backfill=True, t0=t0, false_signal="confirmed"),
    )

    metrics = _publish(
        tmp_path, [_failure()], NOW + timedelta(hours=1), evidence=evidence, evidence_state="loaded"
    )

    rate = metrics["confirmed_false_failure_rate"]
    assert (rate["confirmed"], rate["assessed"], rate["executions"]) == (1, 1, 50)
    assert rate["outside_denominator"] == 1
    assert rate["rate_percent"] == 2.0
    assert metrics["application_failures"]["classified"] == 2


def test_failure_counts_only_while_its_execution_is_in_the_denominator(tmp_path: Path) -> None:
    generated = datetime(2026, 7, 1, 10, 12, 30, tzinfo=UTC)  # 5 minutes after t0
    _generate_history(tmp_path, generated)
    _publish(tmp_path, [_failure()], NOW, evidence_state="empty")
    evidence = _evidence(tmp_path, _record(false_signal="confirmed"))

    # The window starts between t0 and the history entry: counted on both sides.
    inside = _publish(
        tmp_path,
        [],
        generated + timedelta(days=30, minutes=-3),
        evidence=evidence,
        evidence_state="loaded",
    )
    # The window starts after the history entry: counted on neither side.
    outside = _publish(
        tmp_path,
        [],
        generated + timedelta(days=30, minutes=1),
        evidence=evidence,
        evidence_state="loaded",
    )

    rate_in = inside["confirmed_false_failure_rate"]
    assert (rate_in["status"], rate_in["confirmed"], rate_in["executions"]) == ("ok", 1, 50)
    rate_out = outside["confirmed_false_failure_rate"]
    assert (rate_out["status"], rate_out["confirmed"], rate_out["executions"]) == (
        INSUFFICIENT,
        0,
        0,
    )


@pytest.mark.parametrize(
    "failed", [(), ("other-0",)], ids=["only-passed-executions", "other-failed-execution"]
)
def test_failure_counts_only_when_its_own_execution_is_in_the_denominator(
    tmp_path: Path, failed: tuple[str, ...]
) -> None:
    # The run's history entry is in the denominator, but it does not count this failed execution.
    _generate_history(tmp_path, NOW, failed=failed)
    evidence = _evidence(tmp_path, _record(false_signal="confirmed"))

    metrics = _publish(
        tmp_path, [_failure()], NOW + timedelta(hours=1), evidence=evidence, evidence_state="loaded"
    )

    rate = metrics["confirmed_false_failure_rate"]
    assert (rate["status"], rate["confirmed"], rate["executions"]) == (INSUFFICIENT, 0, 50)
    assert rate["outside_denominator"] == 1
    stored = (tmp_path / "site" / "dashboard-history" / "nightly" / FAILURE_EVENTS_FILE).read_text(
        encoding="utf-8"
    )
    assert "history_uuid" not in stored


def test_a_stored_link_to_an_execution_missing_from_the_entry_is_not_counted(
    tmp_path: Path,
) -> None:
    entry_uuid = _generate_history(tmp_path, NOW, failed=("other-0",))
    events, _ = failure_events("nightly", [_failure()])
    event = {k: v for k, v in events[0].items() if k != "result_id"}
    upsert_failure_events(
        tmp_path / "site" / "dashboard-history" / "nightly" / FAILURE_EVENTS_FILE,
        [{**event, "history_uuid": entry_uuid, "history_result_id": _md5("f00-0")}],
    )
    evidence = _evidence(tmp_path, _record(false_signal="confirmed"))

    metrics = _publish(
        tmp_path, [], NOW + timedelta(hours=1), evidence=evidence, evidence_state="loaded"
    )

    rate = metrics["confirmed_false_failure_rate"]
    assert (rate["confirmed"], rate["assessed"], rate["outside_denominator"]) == (0, 0, 1)


def test_invalid_evidence_is_treated_as_unavailable(tmp_path: Path) -> None:
    evidence = _evidence(tmp_path, _record(note="free text"))

    metrics = _publish(tmp_path, [_failure()], NOW, evidence=evidence, evidence_state="loaded")

    assert metrics["evidence"] == {"state": "unavailable"}
    assert metrics["failure_analysis_time"]["status"] == EVIDENCE_UNAVAILABLE


def test_html_is_escaped(tmp_path: Path) -> None:
    site = tmp_path / "site"
    history = site / "dashboard-history" / "nightly"
    history.mkdir(parents=True)
    entry = _history_entry(1, {"a": "passed"})
    next(iter(entry["testResults"].values()))["name"] = "<script>x</script>"
    (history / "history.jsonl").write_text(json.dumps(entry) + "\n", encoding="utf-8")

    build(site, tmp_path / "none", None, NOW)

    page = (site / "metrics.html").read_text(encoding="utf-8")
    assert "<script>x" not in page
    assert "&lt;script&gt;x" in page


def test_diagnostic_input_is_refused(tmp_path: Path) -> None:
    input_dir = _write_input(tmp_path, "diagnostic", [_result()])

    assert main(["--site", str(tmp_path / "site"), "--input", str(input_dir)]) == 1


def test_maintenance_summary_groups_by_month_newest_first() -> None:
    test = "tests.ui.test_cart::test_add[chromium]"
    records = [
        {"month": "2026-06", "junit_id": test, "minutes": 30, "decision": "fixed"},
        {"month": "2026-07", "junit_id": test, "minutes": 15, "decision": "kept"},
        {"month": "2026-07", "junit_id": test, "minutes": 45, "decision": "moved"},
    ]

    summary = maintenance_metrics(records)

    assert summary["status"] == "ok"
    assert summary["months"] == [
        {"month": "2026-07", "records": 2, "minutes": 60, "decisions": {"moved": 1, "kept": 1}},
        {"month": "2026-06", "records": 1, "minutes": 30, "decisions": {"fixed": 1}},
    ]


def test_invalid_maintenance_file_is_shown_not_fatal(tmp_path: Path) -> None:
    site = tmp_path / "site"
    input_dir = _write_input(tmp_path, "pr_smoke", [_result()])
    broken = tmp_path / "maintenance.jsonl"
    broken.write_text('{"month": "2026-07", "note": "free text"}\n', encoding="utf-8")

    metrics = build(site, input_dir, "1", NOW, maintenance=broken)

    assert metrics["maintenance"] == {"status": MAINTENANCE_INVALID, "months": []}
    assert MAINTENANCE_INVALID in (site / "metrics.html").read_text(encoding="utf-8")
