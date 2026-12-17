"""Second protection layer before anything reaches gh-pages (6.1, R-REP-02, R-ART-09).

Checks the site directory that the publish job is about to commit:
- only R-REP-02 content at the top level, per-suite folders only for suites with dashboard history;
- no forbidden artifact names (trace, HAR, storage state, archives) and no attachments;
- no CI secret value (and Basic-auth encodings) in any file;
- no generated email prefix (`ps-reg-`, `ps-guest-`) in any file, so no generated registration or
  guest email can reach GitHub Pages (R-ART-06);
- no order-confirmation URL fragment (`id_order=`, `order-confirmation?`) in any file, so no order
  id or key can reach GitHub Pages (R-STATE-05);
- no third-party analytics reference (`googletagmanager`, `gtag(`) in any file;
- no 6.1 keyword (`Authorization`, `Bearer`, `password`, `cookie`, `set-cookie`, `token`,
  `storage_state`) and no `find_leaks` finding in text files.

Exemption from the keyword scan only: a file whose SHA-256 equals a file shipped by the pinned
`allure` npm package in `node_modules` (static report assets, including members of the bundled
`report.tar` archives), computed at check time. Data files (`.json`, `.jsonl`, `.html`) are never
exempt. The secret-value, generated-identifier and confirmation-URL scans apply to every file.
Output names only the path and the kind of finding, never the matched value; any finding exits
non-zero and fails the publish job.

Usage: python -m scripts.check_published_report SITE_DIR [--node-modules node_modules]
"""

import argparse
import fnmatch
import hashlib
import json
import os
import re
import sys
import tarfile
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Final

from config.reporting_policy import POLICIES
from config.settings import (
    CONFIRMATION_URL_FRAGMENTS,
    FORBIDDEN_ARTIFACT_PATTERNS,
    GENERATED_IDENTIFIER_PREFIXES,
)
from support.redaction import find_leaks, known_secret_values

ALLOWED_TOP_LEVEL: Final = frozenset(
    {
        "index.html",
        ".nojekyll",
        "reports",
        "dashboard-history",
        "metrics.html",
        "dashboard-metrics.json",
        "pre-submission",
    }
)
HISTORY_FILES: Final = frozenset({"history.jsonl", "pipeline-runs.jsonl", "failure-events.jsonl"})
DASHBOARD_SUITES: Final = frozenset(
    key for key, policy in POLICIES.items() if policy.history_retention_days is not None
)
DATA_SUFFIXES: Final = frozenset({".json", ".jsonl", ".html", ".htm"})
KEYWORDS: Final = re.compile(
    r"authorization|bearer|password|set-cookie|cookie|token|storage_state", re.IGNORECASE
)
# Applies to every file, vendor assets included: a changed Allure template that
# `strip_report_analytics.py` no longer recognises must fail the check.
ANALYTICS: Final = re.compile(rb"googletagmanager|gtag\(", re.IGNORECASE)
ALLURE_PACKAGE_DIRS: Final = ("allure", "@allurereport")
_BINARY_PROBE_BYTES: Final = 8192


class CheckError(Exception):
    """The check cannot run reliably (fail closed)."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pinned_allure_version(package_json: Path) -> str:
    try:
        manifest = json.loads(package_json.read_text(encoding="utf-8"))
        version = manifest["devDependencies"]["allure"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise CheckError(f"{package_json.name}: pinned allure version not found") from error
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise CheckError(f"{package_json.name}: allure is not pinned to an exact version")
    return version


def vendor_hashes(node_modules: Path, expected_version: str) -> frozenset[str]:
    """SHA-256 of every file shipped by the installed, pinned allure packages."""
    manifest = node_modules / "allure" / "package.json"
    try:
        installed = json.loads(manifest.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError) as error:
        raise CheckError("allure is not installed; run npm ci first") from error
    if installed != expected_version:
        raise CheckError("installed allure version differs from the pinned version")
    hashes: set[str] = set()
    for package_dir in ALLURE_PACKAGE_DIRS:
        for path in sorted((node_modules / package_dir).rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            hashes.add(_sha256(path.read_bytes()))
            if path.suffix == ".tar":
                with tarfile.open(path) as archive:
                    for member in archive:
                        stream = archive.extractfile(member) if member.isfile() else None
                        if stream is not None:
                            hashes.add(_sha256(stream.read()))
    return frozenset(hashes)


def _structure_findings(site: Path) -> dict[str, list[str]]:
    problems: dict[str, list[str]] = {}
    for entry in sorted(site.iterdir()):
        if entry.name == ".git":
            continue
        if entry.name not in ALLOWED_TOP_LEVEL:
            problems.setdefault(entry.name, []).append("not_allowlisted")
    for folder in ("reports", "dashboard-history"):
        root = site / folder
        if not root.is_dir():
            continue
        for entry in sorted(root.iterdir()):
            if not entry.is_dir() or entry.name not in DASHBOARD_SUITES:
                problems.setdefault(f"{folder}/{entry.name}", []).append("not_a_dashboard_suite")
    history = site / "dashboard-history"
    if history.is_dir():
        for path in sorted(history.rglob("*")):
            relative = path.relative_to(site).as_posix()
            if path.is_file() and (path.name not in HISTORY_FILES or path.parent.parent != history):
                problems.setdefault(relative, []).append("not_allowlisted")
    for path in sorted(site.rglob("*")):
        if path.is_dir() and path.name.lower() == "attachments" and any(path.iterdir()):
            problems.setdefault(path.relative_to(site).as_posix(), []).append("attachments")
        if path.is_symlink():
            problems.setdefault(path.relative_to(site).as_posix(), []).append("symlink")
    return problems


def scan_file(path: Path, secrets: Sequence[str], vendor: frozenset[str]) -> list[str]:
    """Finding kinds for one published file; empty means clean."""
    findings: list[str] = []
    if any(fnmatch.fnmatch(path.name.lower(), pattern) for pattern in FORBIDDEN_ARTIFACT_PATTERNS):
        findings.append("forbidden_artifact")
    data = path.read_bytes()
    if any(secret.encode() in data for secret in secrets):
        findings.append("secret_value")
    if any(prefix.encode() in data for prefix in GENERATED_IDENTIFIER_PREFIXES):
        findings.append("generated_identifier")
    if any(fragment.encode() in data for fragment in CONFIRMATION_URL_FRAGMENTS):
        findings.append("confirmation_url")
    if ANALYTICS.search(data):
        findings.append("analytics_tag")
    exempt = path.suffix.lower() not in DATA_SUFFIXES and _sha256(data) in vendor
    if exempt:
        return findings
    if b"\x00" in data[:_BINARY_PROBE_BYTES]:
        findings.append("unexpected_binary")
        return findings
    text = data.decode("utf-8", errors="replace")
    if KEYWORDS.search(text):
        findings.append("sensitive_keyword")
    findings.extend(kind for kind in find_leaks(text, secrets) if kind not in findings)
    return findings


def check_site(
    site: Path, vendor: frozenset[str], environ: Mapping[str, str] | None = None
) -> dict[str, list[str]]:
    if not site.is_dir():
        raise CheckError(f"{site.name}: site directory does not exist")
    secrets = known_secret_values(environ)
    problems = _structure_findings(site)
    files: Iterable[Path] = (
        p
        for p in sorted(site.rglob("*"))
        if p.is_file() and ".git" not in p.relative_to(site).parts
    )
    for path in files:
        try:
            findings = scan_file(path, secrets, vendor)
        except OSError:
            findings = ["unreadable"]
        if findings:
            problems.setdefault(path.relative_to(site).as_posix(), []).extend(findings)
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("--node-modules", type=Path, default=Path("node_modules"))
    parser.add_argument("--package-json", type=Path, default=Path("package.json"))
    args = parser.parse_args(argv)
    try:
        vendor = vendor_hashes(args.node_modules, pinned_allure_version(args.package_json))
        problems = check_site(args.site, vendor, os.environ)
    except CheckError as error:
        sys.stderr.write(f"::error title=Published report check::{error}\n")
        return 1
    for name, kinds in problems.items():
        sys.stderr.write(f"::error title=Published report check::{name}: {', '.join(kinds)}\n")
    if problems:
        sys.stderr.write("Published report check failed: nothing is published.\n")
        return 1
    sys.stdout.write("Published report check passed.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
