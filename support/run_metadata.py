"""Secret-free `run-metadata.json` and its summary (5.6).

Only allowlisted fields are written, and the result is scanned for leaks before it is saved.
"""

import json
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from config.environments import TRAINING
from support.redaction import find_leaks, redact_text, strip_query

RETRY_CLASSIFICATIONS: Final = frozenset({"none", "retry_eligible_infrastructure", "not_eligible"})
RETRY_CLASSIFICATION_VAR: Final = "RETRY_CLASSIFICATION"
# R-EVID-03: Allure label with the JUnit `classname::name`, the test part of the event key.
JUNIT_ID_LABEL: Final = "junit_id"
TRIGGER_VAR: Final = "GITHUB_EVENT_NAME"
# Written by the first step of every CI test job (`date -u`); runner queue time is not included.
PIPELINE_STARTED_AT_VAR: Final = "PIPELINE_STARTED_AT"
_ISO_UTC: Final = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_JOB: Final = re.compile(r"[A-Za-z0-9_-]{1,64}")
_OUTCOMES: Final = {
    0: "passed",
    1: "failed",
    2: "interrupted",
    3: "internal_error",
    4: "usage_error",
    5: "no_tests_collected",
}


class MetadataLeakError(RuntimeError):
    pass


def iso_utc(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def outcome_name(exit_status: int) -> str:
    return _OUTCOMES.get(int(exit_status), "unknown")


def ci_run_url(environ: Mapping[str, str]) -> str | None:
    """Run URL from the CI platform variables; None outside CI."""
    server = environ.get("GITHUB_SERVER_URL", "").rstrip("/")
    repository = environ.get("GITHUB_REPOSITORY", "")
    run_id = environ.get("GITHUB_RUN_ID", "")
    if not (server.startswith("https://") and repository and run_id.isdigit()):
        return None
    return strip_query(f"{server}/{repository}/actions/runs/{run_id}")


def pipeline_started_at(
    environ: Mapping[str, str], started_at: datetime, finished_at: datetime
) -> datetime:
    """Job start from `PIPELINE_STARTED_AT`; the pytest start when it is missing or invalid."""
    value = environ.get(PIPELINE_STARTED_AT_VAR, "").strip()
    if not _ISO_UTC.fullmatch(value):
        return started_at
    try:
        moment = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return started_at
    return moment if moment <= finished_at else started_at


def retry_classification(environ: Mapping[str, str]) -> str:
    value = environ.get(RETRY_CLASSIFICATION_VAR, "none").strip()
    return value if value in RETRY_CLASSIFICATIONS else "none"


def event_identity(environ: Mapping[str, str]) -> dict[str, Any]:
    """R-EVID-03: run_id, run_attempt, and job of the CI job attempt; None when unknown.

    A missing attempt is never defaulted to 1, so a rerun cannot be mistaken for the first attempt.
    """
    run_id = environ.get("GITHUB_RUN_ID", "").strip()
    attempt = environ.get("GITHUB_RUN_ATTEMPT", "").strip()
    job = environ.get("GITHUB_JOB", "").strip()
    return {
        "run_id": run_id if run_id.isdigit() else None,
        "run_attempt": int(attempt) if attempt.isdigit() and int(attempt) > 0 else None,
        "job": job if _JOB.fullmatch(job) else None,
    }


def build_run_metadata(
    *,
    started_at: datetime,
    finished_at: datetime,
    suite: str | None,
    marker_expression: str,
    worker_count: int,
    browser_name: str | None,
    browser_version: str | None,
    exit_status: int,
    test_sha: str | None,
    test_ref: str | None,
    environ: Mapping[str, str],
) -> dict[str, Any]:
    pipeline_start = pipeline_started_at(environ, started_at, finished_at)
    return {
        "started_at": iso_utc(started_at),
        "finished_at": iso_utc(finished_at),
        "duration_seconds": round((finished_at - started_at).total_seconds(), 1),
        "pipeline_started_at": iso_utc(pipeline_start),
        "pipeline_finished_at": iso_utc(finished_at),
        "pipeline_duration_seconds": round((finished_at - pipeline_start).total_seconds(), 1),
        "run_url": ci_run_url(environ),
        "trigger": environ.get(TRIGGER_VAR) or "local",
        "suite": suite,
        "markers": redact_text(marker_expression),
        "worker_count": worker_count,
        "browser": browser_name,
        "browser_version": browser_version,
        "outcome": outcome_name(exit_status),
        "environment": TRAINING.name,
        "environment_id": TRAINING.name,
        "base_url": strip_query(TRAINING.base_url),
        "test_sha": test_sha,
        "test_ref": redact_text(test_ref) if test_ref else None,
        "retry_classification": retry_classification(environ),
        **event_identity(environ),
    }


def write_run_metadata(path: Path, metadata: Mapping[str, Any]) -> None:
    """Write the JSON file; refuse to write anything that still looks like a leak."""
    text = json.dumps(metadata, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    leaks = find_leaks(text)
    if leaks:
        raise MetadataLeakError(f"run metadata contains sensitive data: {', '.join(leaks)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def render_summary(metadata: Mapping[str, Any]) -> str:
    rows: Sequence[tuple[str, str]] = (
        ("Outcome", str(metadata["outcome"])),
        ("Suite", str(metadata["suite"] or "unset")),
        ("Markers", str(metadata["markers"] or "-")),
        ("Environment", str(metadata["environment_id"])),
        ("Base URL", str(metadata["base_url"])),
        ("Browser", f"{metadata['browser'] or '-'} {metadata['browser_version'] or ''}".strip()),
        ("Workers", str(metadata["worker_count"])),
        ("Duration", f"{metadata['duration_seconds']} s"),
        ("Pipeline duration", f"{metadata.get('pipeline_duration_seconds', '-')} s"),
        ("Test SHA", str(metadata["test_sha"] or "unknown")),
        ("Ref", str(metadata["test_ref"] or "unknown")),
        ("Run", str(metadata["run_url"] or "local run")),
        ("Retry classification", str(metadata["retry_classification"])),
    )
    lines = ["### Run metadata", "", "| Field | Value |", "| --- | --- |"]
    lines.extend(f"| {name} | {value} |" for name, value in rows)
    return "\n".join(lines) + "\n"
