"""Conditions of the controlled state-changing exceptions (R-STATE-02 to R-STATE-04, strategy 4.2).

Pure functions so the guards can be unit-tested without a browser or CI. `registration_problems`
and `order_confirmation_problems` return the unmet conditions (names only, never values); an empty
list means the state-changing action may be submitted.
"""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from config.settings import (
    DEDICATED_ACCOUNT_LOCK_GROUP,
    ORDER_CONFIRMATION_INPUT,
    ORDER_CONFIRMATION_JOB,
    ORDER_CONFIRMATION_LOCK_VAR,
    ORDER_CONFIRMATION_MARKER_EXPRESSION,
    ORDER_CONFIRMATION_SUITE,
    REGISTRATION_CRON,
    REGISTRATION_JOB,
    REGISTRATION_LOCK_GROUP,
    REGISTRATION_LOCK_VAR,
    REGISTRATION_MARKER_EXPRESSION,
    REGISTRATION_SUITE,
    TEST_SUITE_VAR,
)


def _event_payload(environ: Mapping[str, str]) -> dict[str, Any] | None:
    """The GitHub event payload from `GITHUB_EVENT_PATH`; None when missing or unreadable."""
    event_path = environ.get("GITHUB_EVENT_PATH", "")
    if not event_path:
        return None
    try:
        payload = json.loads(Path(event_path).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def scheduled_cron(environ: Mapping[str, str]) -> str | None:
    """The `schedule` value of the triggering event, read from the GitHub event payload."""
    payload = _event_payload(environ)
    value = payload.get("schedule") if payload is not None else None
    return value if isinstance(value, str) else None


def dispatch_inputs(environ: Mapping[str, str]) -> dict[str, Any]:
    """`inputs` of a workflow_dispatch event from the payload (never from env variables)."""
    payload = _event_payload(environ)
    inputs = payload.get("inputs") if payload is not None else None
    return inputs if isinstance(inputs, dict) else {}


def _is_true_input(value: object) -> bool:
    # A boolean dispatch input arrives as JSON true; the string form is accepted, nothing else.
    return value is True or value == "true"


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
    if _xdist_active(environ, numprocesses):
        problems.append("more than one worker (pytest-xdist is active)")
    if environ.get(REGISTRATION_LOCK_VAR) != REGISTRATION_LOCK_GROUP:
        problems.append(f"{REGISTRATION_LOCK_VAR} is not {REGISTRATION_LOCK_GROUP}")
    return problems


def _xdist_active(environ: Mapping[str, str], numprocesses: object) -> bool:
    return bool(environ.get("PYTEST_XDIST_WORKER")) or (
        isinstance(numprocesses, int) and numprocesses > 0
    )


def order_confirmation_problems(
    environ: Mapping[str, str], markexpr: str | None, numprocesses: object
) -> list[str]:
    """Unmet R-STATE-03/R-STATE-04/R-PAR-03 conditions; names only, never environment values."""
    problems: list[str] = []
    inputs = dispatch_inputs(environ)
    if environ.get("GITHUB_ACTIONS") != "true":
        problems.append("not running in GitHub Actions")
    if environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch":
        problems.append("trigger is not workflow_dispatch")
    if not _is_true_input(inputs.get(ORDER_CONFIRMATION_INPUT)):
        problems.append(f"input {ORDER_CONFIRMATION_INPUT} is not true")
    if inputs.get("suite") != ORDER_CONFIRMATION_SUITE:
        problems.append(f"input suite is not {ORDER_CONFIRMATION_SUITE}")
    if environ.get("GITHUB_JOB") != ORDER_CONFIRMATION_JOB:
        problems.append(f"job is not {ORDER_CONFIRMATION_JOB}")
    if (markexpr or "").strip() != ORDER_CONFIRMATION_MARKER_EXPRESSION:
        problems.append(
            f"marker expression is not exactly '{ORDER_CONFIRMATION_MARKER_EXPRESSION}'"
        )
    if _xdist_active(environ, numprocesses):
        problems.append("more than one worker (pytest-xdist is active)")
    if environ.get(ORDER_CONFIRMATION_LOCK_VAR) != DEDICATED_ACCOUNT_LOCK_GROUP:
        problems.append(f"{ORDER_CONFIRMATION_LOCK_VAR} is not {DEDICATED_ACCOUNT_LOCK_GROUP}")
    return problems
