"""Write the reporting-policy values of one suite to `GITHUB_OUTPUT` (R-REP-01).

The workflow reads retention and notification values only from these outputs; it never repeats
them. An unknown suite exits non-zero.

Usage: python -m scripts.export_reporting_policy --suite <key>
"""

import argparse
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from config.reporting_policy import SuitePolicy, get_policy


def policy_outputs(policy: SuitePolicy) -> dict[str, str]:
    return {
        "metadata_retention_days": str(policy.metadata_retention_days),
        "detailed_artifact_retention_days": str(policy.detailed_artifact_retention_days),
        "history_retention_days": (
            "" if policy.history_retention_days is None else str(policy.history_retention_days)
        ),
        "notification_mode": policy.notification_mode.value,
        "notification_channels": ",".join(policy.notification_channels),
        "failure_artifact_types": ",".join(sorted(t.value for t in policy.failure_artifact_types)),
    }


def write_outputs(outputs: Mapping[str, str], target: Path | None) -> None:
    lines = "".join(f"{name}={value}\n" for name, value in outputs.items())
    if target is None:
        sys.stdout.write(lines)
        return
    with target.open("a", encoding="utf-8") as handle:
        handle.write(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", required=True)
    args = parser.parse_args(argv)
    try:
        policy = get_policy(args.suite)
    except ValueError as error:
        sys.stderr.write(f"{error}\n")
        return 2
    output = os.environ.get("GITHUB_OUTPUT")
    write_outputs(policy_outputs(policy), Path(output) if output else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
