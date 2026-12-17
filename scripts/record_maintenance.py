"""Record test maintenance in the same PR as the test change (R-EVID-02, R-EVID-03).

Appends one validated line to `data/maintenance-records.jsonl`. The PR author runs it when a PR
fixes, moves, removes, or after analysis explicitly keeps a test; the PR template checkbox and the
reviewer check that the record exists. The stable test ID is the JUnit `classname::name` that the
CI job summary prints for a failed test (for example
`tests.ui.test_cart::test_add_product_to_cart[chromium]`). The month defaults to the current UTC
month.

Usage: python -m scripts.record_maintenance --junit-id ID --minutes 30 --decision fixed
       [--month 2026-07] [--file data/maintenance-records.jsonl]
"""

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from support.maintenance import (
    DECISIONS,
    MAINTENANCE_FILE,
    MaintenanceError,
    load_records,
    validate_record,
)


def append_record(path: Path, record: dict[str, object]) -> dict[str, object]:
    checked = validate_record(record)
    load_records(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(checked, sort_keys=True) + "\n")
    return checked


def main(argv: Sequence[str] | None = None, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junit-id", required=True)
    parser.add_argument("--minutes", required=True, type=int)
    parser.add_argument("--decision", required=True, choices=DECISIONS)
    parser.add_argument("--month", default=None)
    parser.add_argument("--file", type=Path, default=MAINTENANCE_FILE)
    args = parser.parse_args(argv)
    month = args.month or (now or datetime.now(UTC)).strftime("%Y-%m")
    try:
        record = append_record(
            args.file,
            {
                "month": month,
                "junit_id": args.junit_id.strip(),
                "minutes": args.minutes,
                "decision": args.decision,
            },
        )
    except MaintenanceError as error:
        print(f"record-maintenance: {error}", file=sys.stderr)
        return 1
    print(
        f"recorded maintenance for {record['month']}: {record['decision']}, {record['minutes']} min"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
