"""Conditions of the controlled registration exception (R-STATE-02, R-STATE-04, strategy 4.2).

Pure functions so the guard can be unit-tested without a browser or CI. `registration_problems`
returns the unmet conditions; an empty list means registration may be submitted.
"""

import json
from collections.abc import Mapping
from pathlib import Path

from config.settings import (
    REGISTRATION_CRON,
    REGISTRATION_JOB,
    REGISTRATION_LOCK_GROUP,
    REGISTRATION_LOCK_VAR,
    REGISTRATION_MARKER_EXPRESSION,
    REGISTRATION_SUITE,
    TEST_SUITE_VAR,
)


def scheduled_cron(environ: Mapping[str, str]) -> str | None:
    """The `schedule` value of the triggering event, read from the GitHub event payload."""
    event_path = environ.get("GITHUB_EVENT_PATH", "")
    if not event_path:
        return None
    try:
        payload = json.loads(Path(event_path).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    value = payload.get("schedule") if isinstance(payload, dict) else None
    return value if isinstance(value, str) else None


def registration_problems(
    environ: Mapping[str, str], markexpr: str | None, numprocesses: object
) -> list[str]:
    """Unmet R-STATE-02/R-STATE-04 conditions; names only, never values from the environment."""
    problems: list[str] = []
    if environ.get("GITHUB_ACTIONS") != "true":
        problems.append("not running in GitHub Actions")
    if environ.get("GITHUB_EVENT_NAME") != "schedule":
        problems.append("trigger is not schedule")
    if scheduled_cron(environ) != REGISTRATION_CRON:
        problems.append(f"schedule is not '{REGISTRATION_CRON}'")
    if environ.get("GITHUB_JOB") != REGISTRATION_JOB:
        problems.append(f"job is not {REGISTRATION_JOB}")
    if environ.get(TEST_SUITE_VAR) != REGISTRATION_SUITE:
        problems.append(f"{TEST_SUITE_VAR} is not {REGISTRATION_SUITE}")
    if (markexpr or "").strip() != REGISTRATION_MARKER_EXPRESSION:
        problems.append(f"marker expression is not exactly '{REGISTRATION_MARKER_EXPRESSION}'")
    if environ.get("PYTEST_XDIST_WORKER") or (isinstance(numprocesses, int) and numprocesses > 0):
        problems.append("more than one worker (pytest-xdist is active)")
    if environ.get(REGISTRATION_LOCK_VAR) != REGISTRATION_LOCK_GROUP:
        problems.append(f"{REGISTRATION_LOCK_VAR} is not {REGISTRATION_LOCK_GROUP}")
    return problems
