"""Leak gate: nothing leaves the job unless these directories are clean (R-ART-09, R-ART-07).

Scans every file under the given directories before upload. Text files go through
`support.redaction.find_leaks`; every file is also searched for the exact CI secret values (and
their Basic-auth encodings), and trace/HAR/storage-state files are refused. With
`--forbid-generated-identifiers` any generated email prefix (`ps-reg-`, `ps-guest-`) and any
order-confirmation URL fragment (`id_order=`, `order-confirmation?`) also fail the gate: those
values are redacted or never recorded in-process, so a match means that was bypassed. A crash
may leave unredacted files behind, so this runs `if: always()` and its result gates every upload.
Output lists only the relative path and the kind of finding, never the matched value.

Usage: python -m scripts.check_run_outputs [--forbid-generated-identifiers] [DIR ...]
"""

import argparse
import fnmatch
import os
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Final

from config.settings import (
    ALLURE_RESULTS_DIR,
    CONFIRMATION_URL_FRAGMENTS,
    FORBIDDEN_ARTIFACT_PATTERNS,
    GENERATED_IDENTIFIER_PREFIXES,
    TEST_RESULTS_DIR,
)
from support.redaction import find_leaks, known_secret_values

RETRY_FIRST_ATTEMPT_DIR: Final = "retry-first-attempt"
DEFAULT_DIRECTORIES: Final = (ALLURE_RESULTS_DIR, TEST_RESULTS_DIR, RETRY_FIRST_ATTEMPT_DIR)
_BINARY_PROBE_BYTES: Final = 8192


def _is_binary(data: bytes) -> bool:
    return b"\x00" in data[:_BINARY_PROBE_BYTES]


def scan_file(
    path: Path,
    secrets: Sequence[str],
    forbidden: Sequence[str] = (),
    confirmation_fragments: Sequence[str] = (),
) -> list[str]:
    """Finding kinds for one file; empty means clean."""
    findings: list[str] = []
    if any(fnmatch.fnmatch(path.name.lower(), pattern) for pattern in FORBIDDEN_ARTIFACT_PATTERNS):
        findings.append("forbidden_artifact")
    data = path.read_bytes()
    if any(secret.encode() in data for secret in secrets):
        findings.append("secret_value")
    if any(pattern.encode() in data for pattern in forbidden):
        findings.append("generated_identifier")
    if any(fragment.encode() in data for fragment in confirmation_fragments):
        findings.append("confirmation_url")
    if not _is_binary(data):
        text = data.decode("utf-8", errors="replace")
        findings.extend(kind for kind in find_leaks(text, secrets) if kind not in findings)
    return findings


def scan_directories(
    directories: Iterable[Path],
    environ: Mapping[str, str] | None = None,
    forbidden: Sequence[str] = (),
    confirmation_fragments: Sequence[str] = (),
) -> dict[str, list[str]]:
    secrets = known_secret_values(environ)
    problems: dict[str, list[str]] = {}
    for directory in directories:
        if not directory.exists():
            continue
        files = [directory] if directory.is_file() else sorted(p for p in directory.rglob("*"))
        for path in files:
            if not path.is_file():
                continue
            try:
                findings = scan_file(path, secrets, forbidden, confirmation_fragments)
            except OSError:
                findings = ["unreadable"]
            if findings:
                problems[path.as_posix()] = findings
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs="*", default=list(DEFAULT_DIRECTORIES))
    parser.add_argument(
        "--forbid-generated-identifiers",
        action="store_true",
        help=(
            "also fail on generated email prefixes (ps-reg-, ps-guest-) and order-confirmation"
            " URL fragments (id_order=, order-confirmation?) in any file"
        ),
    )
    args = parser.parse_args(argv)
    strict = args.forbid_generated_identifiers
    problems = scan_directories(
        [Path(d) for d in args.directories],
        os.environ,
        GENERATED_IDENTIFIER_PREFIXES if strict else (),
        CONFIRMATION_URL_FRAGMENTS if strict else (),
    )
    for name, kinds in problems.items():
        sys.stderr.write(f"::error title=Leak gate::{name}: {', '.join(kinds)}\n")
    if problems:
        sys.stderr.write("Leak gate failed: nothing from this job is uploaded.\n")
        return 1
    sys.stdout.write("Leak gate passed.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
