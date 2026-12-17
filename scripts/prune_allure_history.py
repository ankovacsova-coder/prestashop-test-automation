"""Drop dashboard history older than the suite's retention (R-REP-01, R-REP-03, 6.2).

Prunes `dashboard-history/<suite>/history.jsonl` (Allure Report 3 history, `timestamp` in ms) and
`dashboard-history/<suite>/pipeline-runs.jsonl` (`pipeline_finished_at`, ISO 8601 UTC) and
`dashboard-history/<suite>/failure-events.jsonl` (`t0`, ISO 8601 UTC). The
retention comes only from `config.reporting_policy`; a suite without dashboard history
(`diagnostic`) is refused. A malformed line fails the run and leaves the files unchanged.

Usage: python -m scripts.prune_allure_history --suite nightly [--history-dir site/dashboard-history]
"""

import argparse
import json
import os
import sys
import tempfile
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final

from config.reporting_policy import get_policy

HISTORY_FILE: Final = "history.jsonl"
PIPELINE_RUNS_FILE: Final = "pipeline-runs.jsonl"
FAILURE_EVENTS_FILE: Final = "failure-events.jsonl"
DEFAULT_HISTORY_DIR: Final = Path("site") / "dashboard-history"


class PruneError(Exception):
    """Any condition that must stop the publish job."""


def _history_time(record: dict[str, Any]) -> datetime:
    timestamp = record.get("timestamp")
    if not isinstance(timestamp, int) or isinstance(timestamp, bool):
        raise ValueError("timestamp is missing")
    return datetime.fromtimestamp(timestamp / 1000, tz=UTC)


def _iso_field(field: str) -> Callable[[dict[str, Any]], datetime]:
    def record_time(record: dict[str, Any]) -> datetime:
        value = record.get(field)
        if not isinstance(value, str):
            raise ValueError(f"{field} is missing")
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError(f"{field} has no time zone")
        return parsed

    return record_time


_pipeline_time = _iso_field("pipeline_finished_at")
_event_time = _iso_field("t0")


def prune_file(
    path: Path, cutoff: datetime, record_time: Callable[[dict[str, Any]], datetime]
) -> int:
    """Rewrite `path` without records older than `cutoff`; returns the number removed."""
    if not path.is_file():
        return 0
    kept: list[str] = []
    removed = 0
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            if not isinstance(record, dict):
                raise ValueError("record is not an object")
            when = record_time(record)
        except ValueError as error:
            raise PruneError(f"{path.name} line {number}: malformed record ({error})") from None
        if when < cutoff:
            removed += 1
        else:
            kept.append(line)
    if removed:
        handle, staging = tempfile.mkstemp(prefix=f".{path.name}-", dir=path.parent)
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write("".join(f"{line}\n" for line in kept))
        os.replace(staging, path)
    return removed


def prune(suite: str, history_dir: Path, now: datetime) -> dict[str, int]:
    days = get_policy(suite).history_retention_days
    if days is None:
        raise PruneError(f"suite {suite!r} creates no dashboard history (R-REP-03)")
    cutoff = now - timedelta(days=days)
    directory = history_dir / suite
    return {
        HISTORY_FILE: prune_file(directory / HISTORY_FILE, cutoff, _history_time),
        PIPELINE_RUNS_FILE: prune_file(directory / PIPELINE_RUNS_FILE, cutoff, _pipeline_time),
        FAILURE_EVENTS_FILE: prune_file(directory / FAILURE_EVENTS_FILE, cutoff, _event_time),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", required=True)
    parser.add_argument("--history-dir", type=Path, default=DEFAULT_HISTORY_DIR)
    parser.add_argument("--now", type=datetime.fromisoformat, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    now = args.now or datetime.now(UTC)
    try:
        removed = prune(args.suite, args.history_dir, now)
    except (PruneError, ValueError) as error:
        print(f"history pruning failed: {error}", file=sys.stderr)
        return 1
    summary = ", ".join(f"{name}: {count}" for name, count in removed.items())
    print(f"pruned {args.suite} history older than the retention ({summary} removed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
