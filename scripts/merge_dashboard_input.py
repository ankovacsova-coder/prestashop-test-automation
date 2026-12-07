"""Merge one job's sanitized Allure results into its suite's dashboard input (6.1, R-REP-03).

Several jobs can feed one suite (pre_submission-critical and order_confirmation both report under
`pre_submission`); `build_dashboard_metrics` then writes one combined record per suite and run.
The sanitizer prefixes every file with the job name, so jobs never share a filename; refusing an
existing target is only a safety net so that no job can overwrite another job's results. Nothing is
copied when a collision is found.

Usage: python -m scripts.merge_dashboard_input --input work/sanitized/<job>
       --output dashboard-input/<suite>
"""

import argparse
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path


class MergeError(Exception):
    """A condition that must stop publication (fail closed)."""


def merge_job_results(source: Path, target: Path) -> int:
    """Copy `*-result.json` from `source` into `target`; refuse any existing target file."""
    if not source.is_dir():
        raise MergeError(f"{source.name}: input directory does not exist")
    files = sorted(source.glob("*-result.json"))
    collisions = [path.name for path in files if (target / path.name).exists()]
    if collisions:
        raise MergeError(f"{target.name}: results would be overwritten: {', '.join(collisions)}")
    target.mkdir(parents=True, exist_ok=True)
    for path in files:
        shutil.copyfile(path, target / path.name)
    return len(files)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        count = merge_job_results(args.input, args.output)
    except MergeError as error:
        print(f"merge failed, nothing published: {error}", file=sys.stderr)
        return 1
    print(f"merged {count} result(s) from {args.input.name} into {args.output.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
