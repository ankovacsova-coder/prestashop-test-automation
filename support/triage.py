"""Triage evidence (R-EVID-01, R-EVID-03, R-EVID-04): record schema, event key, and deadline.

A triage record classifies one failure event. The event key is `run_id + run_attempt + job +
junit_id`; `junit_id` is the JUnit `classname::name` that the job summary also prints. Records
live in `triage-records.jsonl` on the `evidence` branch and are written only by the
`record-triage` workflow. Values are allowlisted; free text, URLs, emails, and error messages are
never stored.
"""

import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from support.redaction import find_leaks, unsafe_identifier

TRIAGE_FILE: Final = "triage-records.jsonl"
EVIDENCE_BRANCH: Final = "evidence"
CATEGORIES: Final = ("application", "test", "data", "environment", "infrastructure")
FLAKY_STATES: Final = ("flaky", "not_flaky", "unknown")
FALSE_SIGNALS: Final = ("confirmed", "not_false", "unknown")
EVENT_FIELDS: Final = ("run_id", "run_attempt", "job", "junit_id")
RECORD_FIELDS: Final = frozenset(
    {
        *EVENT_FIELDS,
        "suite",
        "category",
        "flaky_state",
        "false_signal",
        "decided_at",
        "recorded_at",
        "t0",
        "backfill",
    }
)
# CI job -> reporting suite (config.reporting_policy). `diagnostic` is never published.
JOB_SUITES: Final[Mapping[str, str]] = {
    "pr_smoke": "pr_smoke",
    "nightly-api": "nightly",
    "nightly-ui": "nightly",
    "quarantine": "quarantine",
    "pre_submission-critical": "pre_submission",
    "order_confirmation": "pre_submission",
    "scheduled_registration": "scheduled_registration",
}
_ISO_UTC: Final = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_JOB: Final = re.compile(r"[A-Za-z0-9_-]{1,64}")


class TriageError(ValueError):
    """A record or event that must not be stored or counted."""


def parse_iso(value: Any) -> datetime:
    if not isinstance(value, str) or not _ISO_UTC.fullmatch(value):
        raise TriageError("time is not ISO 8601 UTC (YYYY-MM-DDTHH:MM:SSZ)")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def junit_id(nodeid: str, prefix: str | None = None) -> str:
    """`classname::name` exactly as pytest's JUnit XML writes it (`mangle_test_address`)."""
    path, bracket, params = nodeid.partition("[")
    names = path.split("::")
    names[0] = re.sub(r"\.py$", "", names[0].replace("/", "."))
    names[-1] += bracket + params
    if prefix:
        names.insert(0, prefix)
    return f"{'.'.join(names[:-1])}::{names[-1]}"


def safe_junit_id(value: Any) -> bool:
    return (
        isinstance(value, str)
        and 3 < len(value) <= 300
        and "::" in value
        and not any(c.isspace() for c in value)
        and not unsafe_identifier(value)
    )


def event_key(event: Mapping[str, Any]) -> tuple[str, int, str, str]:
    """The event key; a missing part (including the attempt) is an error, never a default."""
    run_id, attempt, job, junit_id = (event.get(field) for field in EVENT_FIELDS)
    if not (isinstance(run_id, str) and run_id.isdigit()):
        raise TriageError("run_id is missing or not a number")
    if not (isinstance(attempt, int) and not isinstance(attempt, bool) and attempt > 0):
        raise TriageError("run_attempt is missing or not a positive number")
    if not (isinstance(job, str) and job in JOB_SUITES):
        raise TriageError("job is not a published test job")
    if not safe_junit_id(junit_id):
        raise TriageError("junit_id is missing or not a safe JUnit classname::name")
    return run_id, attempt, job, str(junit_id)


def validate_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Checked copy of a triage record; raises TriageError on any unknown or unsafe value."""
    unknown = set(record) - RECORD_FIELDS
    if unknown:
        raise TriageError(f"unknown fields: {', '.join(sorted(unknown))}")
    event_key(record)
    if record.get("suite") != JOB_SUITES[str(record["job"])]:
        raise TriageError("suite does not match the job")
    for field, allowed in (
        ("category", CATEGORIES),
        ("flaky_state", FLAKY_STATES),
        ("false_signal", FALSE_SIGNALS),
    ):
        if record.get(field) not in allowed:
            raise TriageError(f"{field} must be one of: {', '.join(allowed)}")
    if not isinstance(record.get("backfill"), bool):
        raise TriageError("backfill must be true or false")
    recorded = parse_iso(record.get("recorded_at"))
    t0 = None if record.get("t0") is None else parse_iso(record["t0"])
    if t0 is not None and t0 > recorded:
        raise TriageError("t0 is after recorded_at")
    if record.get("decided_at") is not None:
        decided = parse_iso(record["decided_at"])
        if decided > recorded or (t0 is not None and decided < t0):
            raise TriageError("decided_at must lie between t0 and recorded_at")
    if t0 is None and not record["backfill"]:
        raise TriageError("an event without t0 (log-only history) can only be a backfill")
    if find_leaks(repr(sorted(record.items()))):
        raise TriageError("record contains sensitive data")
    return dict(record)


def _last_sunday(year: int, month: int) -> int:
    day = 31
    while datetime(year, month, day).weekday() != 6:
        day -= 1
    return day


def prague_offset(moment: datetime) -> timedelta:
    """UTC offset of Europe/Prague (EU rule: CEST from the last Sunday of March to that of
    October, switching at 01:00 UTC). Computed here because tzdata is not always installed."""
    utc = moment.astimezone(UTC)
    start = datetime(utc.year, 3, _last_sunday(utc.year, 3), 1, tzinfo=UTC)
    end = datetime(utc.year, 10, _last_sunday(utc.year, 10), 1, tzinfo=UTC)
    return timedelta(hours=2 if start <= utc < end else 1)


def triage_deadline(t0: datetime) -> datetime:
    """End (23:59:59 Europe/Prague) of the next working day (Mon-Fri) after t0, in UTC.

    Public holidays are not considered.
    """
    local = t0.astimezone(UTC) + prague_offset(t0)
    day = local.date() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    naive_end = datetime(day.year, day.month, day.day, 23, 59, 59)
    guess = naive_end.replace(tzinfo=UTC) - timedelta(hours=1)
    return naive_end.replace(tzinfo=UTC) - prague_offset(guess)
