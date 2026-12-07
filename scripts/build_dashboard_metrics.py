"""Dashboard metrics that Allure does not render (6.3, R-EVID-04, R-REP-02).

Runs in `publish-dashboard` after `allure generate` and history pruning:
1. upserts exactly one record per suite and CI-run attempt into
   `dashboard-history/<suite>/pipeline-runs.jsonl` (6.1 allowlisted fields only; a suite with
   several jobs uses the earliest pipeline start and the latest pipeline finish);
2. writes `dashboard-metrics.json` and `metrics.html` (aggregates only) and the landing
   `index.html` at the site root.

Metrics: PR smoke feedback time (from `pipeline_*` fields that originate in `run-metadata.json`)
and test stability (status and retries per stable test ID from Allure history). Metrics that
need triage or maintenance records show "no triage data yet" / "no maintenance data yet" until
`record-triage` exists; no value is estimated.

Usage: python -m scripts.build_dashboard_metrics --site site --input dashboard-input
"""

import argparse
import html
import json
import os
import re
import statistics
import sys
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from config.reporting_policy import POLICIES, PR_SMOKE_FEEDBACK_TARGET_MINUTES
from config.settings import JOB_TIMEOUT_MINUTES

METRICS_JSON: Final = "dashboard-metrics.json"
METRICS_HTML: Final = "metrics.html"
INDEX_HTML: Final = "index.html"
HISTORY_DIR: Final = "dashboard-history"
REPORTS_DIR: Final = "reports"
PRE_SUBMISSION_DIR: Final = "pre-submission"
HISTORY_FILE: Final = "history.jsonl"
PIPELINE_RUNS_FILE: Final = "pipeline-runs.jsonl"
NO_TRIAGE: Final = "no triage data yet"
NO_MAINTENANCE: Final = "no maintenance data yet"
PR_SMOKE: Final = "pr_smoke"
PR_SMOKE_RED_MINUTES: Final = JOB_TIMEOUT_MINUTES[PR_SMOKE]
TREND_LENGTH: Final = 20
FAILED_STATUSES: Final = frozenset({"failed", "broken"})
_RUN_URL: Final = re.compile(r"https://[^\s?#]+/actions/runs/\d+")
_ISO_UTC: Final = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


class MetricsError(Exception):
    """Inputs are inconsistent; nothing may be published."""


def _parse_iso(value: str) -> datetime:
    if not _ISO_UTC.fullmatch(value):
        raise MetricsError("pipeline time is not ISO 8601 UTC")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            raise MetricsError(f"{path.name} line {number}: not JSON") from None
        if not isinstance(record, dict):
            raise MetricsError(f"{path.name} line {number}: not an object")
        records.append(record)
    return records


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, staging = tempfile.mkstemp(prefix=f".{path.name}-", dir=path.parent)
    with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(text)
    os.replace(staging, path)


def _params(result: Mapping[str, Any]) -> dict[str, str]:
    return {
        str(p.get("name")): str(p.get("value", ""))
        for p in result.get("parameters", [])
        if isinstance(p, dict)
    }


def load_suite_results(input_dir: Path) -> dict[str, list[dict[str, Any]]]:
    """Sanitized results per suite folder; suites without result files are left out."""
    suites: dict[str, list[dict[str, Any]]] = {}
    if not input_dir.is_dir():
        return suites
    for folder in sorted(p for p in input_dir.iterdir() if p.is_dir()):
        policy = POLICIES.get(folder.name)
        if policy is None or policy.history_retention_days is None:
            raise MetricsError(f"{folder.name}: suite has no dashboard record (R-REP-03)")
        results = []
        for path in sorted(folder.glob("*-result.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                raise MetricsError(f"{path.name}: not JSON") from None
            if not isinstance(data, dict):
                raise MetricsError(f"{path.name}: not an object")
            results.append(data)
        if results:
            suites[folder.name] = results
    return suites


def pipeline_record(
    suite: str, results: Sequence[Mapping[str, Any]], run_attempt: str | None
) -> dict[str, Any]:
    """One record for the suite in this CI-run attempt."""
    params = [_params(result) for result in results]
    starts = [_parse_iso(p["pipeline_started_at"]) for p in params if p.get("pipeline_started_at")]
    finishes = [
        _parse_iso(p["pipeline_finished_at"]) for p in params if p.get("pipeline_finished_at")
    ]
    if not starts or not finishes:
        raise MetricsError(f"{suite}: pipeline times are missing")
    start, finish = min(starts), max(finishes)
    run_urls = {
        str(link.get("url"))
        for result in results
        for link in result.get("links", [])
        if isinstance(link, dict) and link.get("name") == "CI run"
    }
    if len(run_urls) > 1 or any(not _RUN_URL.fullmatch(url) for url in run_urls):
        raise MetricsError(f"{suite}: CI-run links are inconsistent or invalid")
    ci_run = next(iter(run_urls), None)
    if ci_run and run_attempt:
        if not run_attempt.isdigit():
            raise MetricsError("run attempt is not a number")
        ci_run = f"{ci_run}/attempts/{run_attempt}"
    statuses = [str(result.get("status")) for result in results]
    failed = sum(status in FAILED_STATUSES for status in statuses)
    triggers = sorted({p.get("trigger", "") for p in params} - {""})
    shas = sorted({p.get("test_sha", "") for p in params} - {""})
    return {
        "suite": suite,
        "ci_run": ci_run,
        "trigger": triggers[0] if len(triggers) == 1 else ("mixed" if triggers else None),
        "test_sha": shas[0] if len(shas) == 1 else ("mixed" if shas else None),
        "pipeline_started_at": _iso(start),
        "pipeline_finished_at": _iso(finish),
        "pipeline_duration_seconds": round((finish - start).total_seconds(), 1),
        "status": "failed" if failed else "passed",
        "tests": len(statuses),
        "failed": failed,
    }


def _record_key(record: Mapping[str, Any]) -> tuple[str, str]:
    ci_run = record.get("ci_run")
    return ("ci_run", str(ci_run)) if ci_run else ("local", str(record.get("pipeline_started_at")))


def upsert_pipeline_record(path: Path, record: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Replace the record of the same CI-run attempt or append it; sorted by finish time."""
    key = _record_key(record)
    records = [r for r in _read_jsonl(path) if _record_key(r) != key]
    records.append(dict(record))
    records.sort(key=lambda r: str(r.get("pipeline_finished_at", "")))
    _write_atomic(path, "".join(json.dumps(r, sort_keys=True) + "\n" for r in records))
    return records


def feedback_time(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    minutes = [
        round(float(r["pipeline_duration_seconds"]) / 60, 1)
        for r in records
        if isinstance(r.get("pipeline_duration_seconds"), int | float)
    ]
    base: dict[str, Any] = {
        "target_minutes": PR_SMOKE_FEEDBACK_TARGET_MINUTES,
        "red_minutes": PR_SMOKE_RED_MINUTES,
        "source": "pipeline_started_at/pipeline_finished_at from run-metadata.json",
    }
    if not minutes:
        return {**base, "runs": 0, "status": "no pr_smoke runs recorded yet"}
    trend = [
        {
            "finished_at": r.get("pipeline_finished_at"),
            "minutes": round(float(r["pipeline_duration_seconds"]) / 60, 1),
            "status": r.get("status"),
            "ci_run": r.get("ci_run"),
        }
        for r in records[-TREND_LENGTH:]
    ]
    return {
        **base,
        "runs": len(minutes),
        "last_minutes": minutes[-1],
        "median_minutes": round(statistics.median(minutes), 1),
        "max_minutes": max(minutes),
        "over_target": sum(m > PR_SMOKE_FEEDBACK_TARGET_MINUTES for m in minutes),
        "over_red_limit": sum(m > PR_SMOKE_RED_MINUTES for m in minutes),
        "trend": trend,
    }


def _readable_name(result: Mapping[str, Any]) -> str:
    """`fullName`, else `name`, of an Allure history entry; empty when neither is a string."""
    for field in ("fullName", "name"):
        value = result.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def stability_metrics(history: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Status and retries per stable test ID from Allure history (oldest run first)."""
    runs = sorted(history, key=lambda entry: int(entry.get("timestamp", 0)))
    tests: dict[str, dict[str, Any]] = {}
    for run in runs:
        results = run.get("testResults", {})
        if not isinstance(results, dict):
            raise MetricsError("history entry has no test results")
        for key, result in results.items():
            if not isinstance(result, dict):
                continue
            test_id = str(key).split(".", 1)[0]
            status = str(result.get("status", "unknown"))
            retries = result.get("retries") or []
            readable = _readable_name(result)
            entry = tests.setdefault(
                test_id,
                {
                    "test_id": test_id,
                    "name": readable,
                    "executions": 0,
                    "statuses": {},
                    "executions_with_retries": 0,
                    "retries": 0,
                    "status_changes": 0,
                    "last_status": None,
                },
            )
            entry["name"] = readable or entry["name"]
            entry["executions"] += 1
            entry["statuses"][status] = entry["statuses"].get(status, 0) + 1
            if retries:
                entry["executions_with_retries"] += 1
                entry["retries"] += len(retries)
            if entry["last_status"] is not None and entry["last_status"] != status:
                entry["status_changes"] += 1
            entry["last_status"] = status
    rows = sorted(
        tests.values(),
        key=lambda t: (-(t["executions"] - t["statuses"].get("passed", 0)), t["name"]),
    )
    executions = sum(t["executions"] for t in rows)
    return {
        "runs": len(runs),
        "executions": executions,
        "non_passed_executions": sum(
            t["executions"] - t["statuses"].get("passed", 0) for t in rows
        ),
        "executions_with_retries": sum(t["executions_with_retries"] for t in rows),
        "tests": rows,
    }


def build_metrics(
    site: Path, current: Mapping[str, Sequence[Mapping[str, Any]]], now: datetime
) -> dict[str, Any]:
    history_root = site / HISTORY_DIR
    suites = (
        sorted(p.name for p in history_root.iterdir() if p.is_dir())
        if history_root.is_dir()
        else []
    )
    stability = {
        suite: stability_metrics(_read_jsonl(history_root / suite / HISTORY_FILE))
        for suite in suites
    }
    awaiting = {
        suite: sum(str(r.get("status")) in FAILED_STATUSES for r in results)
        for suite, results in current.items()
    }
    return {
        "generated_at": _iso(now),
        "pr_smoke_feedback_time": feedback_time(
            _read_jsonl(history_root / PR_SMOKE / PIPELINE_RUNS_FILE)
        ),
        "test_stability": stability,
        "confirmed_false_failure_rate": NO_TRIAGE,
        "regressions_found": NO_TRIAGE,
        "failure_analysis_time": NO_TRIAGE,
        "maintenance": NO_MAINTENANCE,
        "triage_completeness": {
            "failed_tests_awaiting_analysis_in_this_run": awaiting,
            "untriaged_failures_older_than_one_working_day": NO_TRIAGE,
        },
    }


_STYLE: Final = (
    "body{font-family:system-ui,sans-serif;margin:2rem;max-width:72rem}"
    "table{border-collapse:collapse;margin:.5rem 0 1.5rem}"
    "th,td{border:1px solid #ccc;padding:.25rem .5rem;text-align:left}"
    ".na{color:#666;font-style:italic}"
)


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def _page(title: str, body: str) -> str:
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f"<title>{_e(title)}</title>\n<style>{_STYLE}</style>\n</head>\n<body>\n"
        f"<h1>{_e(title)}</h1>\n{body}\n</body>\n</html>\n"
    )


def _table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    head = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{_e(c)}</td>" for c in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _link(url: Any) -> str:
    return f'<a href="{_e(url)}">CI run</a>' if url else "local"


def render_metrics_html(metrics: Mapping[str, Any]) -> str:
    feedback = metrics["pr_smoke_feedback_time"]
    parts = [
        f"<p>Generated {_e(metrics['generated_at'])} (UTC). Aggregates only; "
        '<a href="index.html">back to the dashboard</a>.</p>',
        "<h2>PR smoke feedback time</h2>",
        f"<p>Target: result within {_e(feedback['target_minutes'])} minutes; above "
        f"{_e(feedback['red_minutes'])} minutes the CI run is red. Measured from the first step of "
        "the test job to the end of the test run; runner queue time is not included.</p>",
    ]
    if feedback["runs"]:
        parts.append(
            _table(
                [
                    "Runs",
                    "Last (min)",
                    "Median (min)",
                    "Max (min)",
                    "Over target",
                    "Over red limit",
                ],
                [
                    [
                        feedback["runs"],
                        feedback["last_minutes"],
                        feedback["median_minutes"],
                        feedback["max_minutes"],
                        feedback["over_target"],
                        feedback["over_red_limit"],
                    ]
                ],
            )
        )
        trend_rows = "".join(
            f"<tr><td>{_e(t['finished_at'])}</td><td>{_e(t['minutes'])}</td>"
            f"<td>{_e(t['status'])}</td><td>{_link(t['ci_run'])}</td></tr>"
            for t in feedback["trend"]
        )
        parts.append(
            "<table><thead><tr><th>Finished (UTC)</th><th>Minutes</th><th>Status</th>"
            f"<th>Run</th></tr></thead><tbody>{trend_rows}</tbody></table>"
        )
    else:
        parts.append(f'<p class="na">{_e(feedback["status"])}</p>')

    parts.append("<h2>Test stability</h2>")
    parts.append(
        f'<p>Confirmed false-failure rate (target below 2% per month): <span class="na">'
        f"{_e(metrics['confirmed_false_failure_rate'])}</span>. Status and retries per stable test "
        "ID (with the readable test name) come from the Allure history of each suite.</p>"
    )
    stability = metrics["test_stability"]
    if not stability:
        parts.append('<p class="na">no dashboard history yet</p>')
    for suite, data in stability.items():
        parts.append(
            f"<h3>{_e(suite)}</h3><p>Runs: {_e(data['runs'])}, executions: "
            f"{_e(data['executions'])}, not passed: {_e(data['non_passed_executions'])}, "
            f"with retries: {_e(data['executions_with_retries'])}</p>"
        )
        parts.append(
            _table(
                [
                    "Stable test ID",
                    "Test name",
                    "Executions",
                    "Statuses",
                    "With retries",
                    "Retries",
                    "Status changes",
                    "Last status",
                ],
                (
                    [
                        t["test_id"],
                        t["name"],
                        t["executions"],
                        ", ".join(f"{k}: {v}" for k, v in sorted(t["statuses"].items())),
                        t["executions_with_retries"],
                        t["retries"],
                        t["status_changes"],
                        t["last_status"],
                    ]
                    for t in data["tests"]
                ),
            )
        )

    completeness = metrics["triage_completeness"]
    awaiting = completeness["failed_tests_awaiting_analysis_in_this_run"]
    parts.append("<h2>Triage and maintenance</h2>")
    parts.append(
        _table(
            ["Metric", "Value"],
            [
                ["Regressions found", metrics["regressions_found"]],
                ["Failure-analysis time", metrics["failure_analysis_time"]],
                ["Maintenance", metrics["maintenance"]],
                [
                    "Untriaged failures older than one working day",
                    completeness["untriaged_failures_older_than_one_working_day"],
                ],
                [
                    "Failed tests awaiting analysis in this run",
                    ", ".join(f"{k}: {v}" for k, v in sorted(awaiting.items())) or "none published",
                ],
            ],
        )
    )
    return _page("PrestaShop test metrics", "\n".join(parts))


def render_index_html(site: Path) -> str:
    reports = site / REPORTS_DIR
    suites = sorted(p.name for p in reports.iterdir() if p.is_dir()) if reports.is_dir() else []
    items = [f'<li><a href="{REPORTS_DIR}/{_e(s)}/index.html">{_e(s)}</a></li>' for s in suites]
    if (site / PRE_SUBMISSION_DIR).is_dir():
        items.append(f'<li><a href="{PRE_SUBMISSION_DIR}/">Pre-submission summaries</a></li>')
    listing = "\n".join(items) if items else '<li class="na">no reports yet</li>'
    body = (
        "<p>Sanitized results of the PrestaShop test automation (environment "
        "<code>training</code>). Detailed reports and artifacts stay in GitHub Actions.</p>\n"
        f"<h2>Allure reports by suite</h2>\n<ul>\n{listing}\n</ul>\n"
        f'<h2>Metrics</h2>\n<p><a href="{METRICS_HTML}">PR smoke feedback time, test stability, '
        "triage and maintenance</a></p>"
    )
    return _page("PrestaShop test dashboard", body)


def build(site: Path, input_dir: Path, run_attempt: str | None, now: datetime) -> dict[str, Any]:
    current = load_suite_results(input_dir)
    for suite, results in current.items():
        upsert_pipeline_record(
            site / HISTORY_DIR / suite / PIPELINE_RUNS_FILE,
            pipeline_record(suite, results, run_attempt),
        )
    metrics = build_metrics(site, current, now)
    _write_atomic(site / METRICS_JSON, json.dumps(metrics, indent=2, sort_keys=True) + "\n")
    _write_atomic(site / METRICS_HTML, render_metrics_html(metrics))
    _write_atomic(site / INDEX_HTML, render_index_html(site))
    return metrics


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--run-attempt", default=os.environ.get("GITHUB_RUN_ATTEMPT"))
    args = parser.parse_args(argv)
    try:
        metrics = build(args.site, args.input, args.run_attempt, datetime.now(UTC))
    except MetricsError as error:
        print(f"dashboard metrics failed: {error}", file=sys.stderr)
        return 1
    suites = ", ".join(metrics["test_stability"]) or "none"
    print(f"wrote {METRICS_JSON}, {METRICS_HTML} and {INDEX_HTML} (history suites: {suites})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
