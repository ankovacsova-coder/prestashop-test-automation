"""Maintenance evidence (R-EVID-02, R-EVID-03): one record per maintained test and PR.

Records live in `data/maintenance-records.jsonl` (schema in `data/schemas/`) and are added in the
same PR as the test change by `scripts/record_maintenance.py`. A record holds only the month, the
stable test ID (JUnit `classname::name`, as in triage), maintenance minutes and the decision; free
text, URLs, emails and error messages are never stored.
"""

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

from support.data_files import DATA_DIR
from support.redaction import find_leaks
from support.triage import safe_junit_id

MAINTENANCE_FILE: Final = DATA_DIR / "maintenance-records.jsonl"
DECISIONS: Final = ("fixed", "moved", "removed", "kept")
FIELDS: Final = frozenset({"month", "junit_id", "minutes", "decision"})
MAX_MINUTES: Final = 6000
_MONTH: Final = re.compile(r"\d{4}-(0[1-9]|1[0-2])")


class MaintenanceError(ValueError):
    """A maintenance record that must not be stored or counted."""


def validate_record(record: Mapping[str, Any]) -> dict[str, Any]:
    if set(record) != FIELDS:
        unknown = sorted(set(record) - FIELDS)
        missing = sorted(FIELDS - set(record))
        raise MaintenanceError(
            f"fields must be exactly {sorted(FIELDS)} (unknown: {unknown}, missing: {missing})"
        )
    if not (isinstance(record["month"], str) and _MONTH.fullmatch(record["month"])):
        raise MaintenanceError("month must be YYYY-MM")
    if not safe_junit_id(record["junit_id"]):
        raise MaintenanceError("junit_id is not a safe JUnit classname::name")
    minutes = record["minutes"]
    if not (isinstance(minutes, int) and not isinstance(minutes, bool)) or not (
        0 < minutes <= MAX_MINUTES
    ):
        raise MaintenanceError(f"minutes must be a whole number from 1 to {MAX_MINUTES}")
    if record["decision"] not in DECISIONS:
        raise MaintenanceError(f"decision must be one of: {', '.join(DECISIONS)}")
    if find_leaks(repr(sorted(record.items()))):
        raise MaintenanceError("record contains sensitive data")
    return dict(record)


def load_records(path: Path = MAINTENANCE_FILE) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if line.strip():
            try:
                records.append(validate_record(json.loads(line)))
            except (ValueError, TypeError) as error:
                raise MaintenanceError(f"line {number} is invalid: {error}") from None
    return records
