"""Run identifiers for unique local test inputs (4.1, R-PAR-01)."""

import uuid
from datetime import UTC, datetime


def new_run_id() -> str:
    return uuid.uuid4().hex[:8]


def utc_date() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")
