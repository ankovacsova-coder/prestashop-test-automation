"""Run identifiers for unique local test inputs (4.1, R-PAR-01)."""

import os
import uuid
from datetime import UTC, datetime

_process_run_id = uuid.uuid4().hex[:8]


def new_run_id() -> str:
    return uuid.uuid4().hex[:8]


def current_run_id() -> str:
    """CI run id when available, otherwise one id per local process (R-ART-02 summaries)."""
    ci_run_id = os.environ.get("GITHUB_RUN_ID", "")
    return ci_run_id if ci_run_id.isdigit() else _process_run_id


def utc_date() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")
