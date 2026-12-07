"""Dashboard metrics: feedback time, stability, triage placeholders (6.3, R-EVID-04)."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from config.reporting_policy import PR_SMOKE_FEEDBACK_TARGET_MINUTES
from scripts.build_dashboard_metrics import (
    NO_MAINTENANCE,
    NO_TRIAGE,
    MetricsError,
    build,
    feedback_time,
    main,
    pipeline_record,
    stability_metrics,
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


def _history_entry(timestamp: int, statuses: dict[str, str], retries: int = 0) -> dict[str, Any]:
    return {
        "uuid": f"run-{timestamp}",
        "timestamp": timestamp,
        "testResults": {
            f"{test_id}.d41d8cd98f00b204e9800998ecf8427e": {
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


def test_build_writes_outputs_with_placeholders_for_triage(tmp_path: Path) -> None:
    site = tmp_path / "site"
    history = site / "dashboard-history" / "pr_smoke"
    history.mkdir(parents=True)
    (history / "history.jsonl").write_text(
        json.dumps(_history_entry(1, {"a": "failed"})) + "\n", encoding="utf-8"
    )
    (site / "reports" / "pr_smoke").mkdir(parents=True)
    input_dir = _write_input(tmp_path, "pr_smoke", [_result("failed")])
    (input_dir / "quarantine").mkdir()

    metrics = build(site, input_dir, "1", NOW)

    assert metrics["pr_smoke_feedback_time"]["last_minutes"] == 7.5
    assert metrics["confirmed_false_failure_rate"] == NO_TRIAGE
    assert metrics["regressions_found"] == NO_TRIAGE
    assert metrics["failure_analysis_time"] == NO_TRIAGE
    assert metrics["maintenance"] == NO_MAINTENANCE
    completeness = metrics["triage_completeness"]
    assert completeness["untriaged_failures_older_than_one_working_day"] == NO_TRIAGE
    assert completeness["failed_tests_awaiting_analysis_in_this_run"] == {"pr_smoke": 1}
    assert not (site / "dashboard-history" / "quarantine").exists()
    assert json.loads((site / "dashboard-metrics.json").read_text(encoding="utf-8")) == metrics
    page = (site / "metrics.html").read_text(encoding="utf-8")
    assert "PR smoke feedback time" in page
    assert "Test stability" in page
    assert NO_TRIAGE in page
    assert 'href="reports/pr_smoke/index.html"' in (site / "index.html").read_text(encoding="utf-8")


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
