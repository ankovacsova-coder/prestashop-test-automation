"""Redaction of raw `allure-results/` in place (R-ART-06, R-ART-09).

allure-pytest takes `statusDetails.message` from the exception, not from the pytest report, and
`raw-allure-results-*` is a public CI artifact, so the raw directory is rewritten before upload.
Files that cannot be parsed are deleted (fail closed).
"""

import json
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from support.artifact_policy import purge_forbidden_artifacts
from support.redaction import REDACTED, redact_text

_TEXT_SUFFIXES: Final = frozenset(
    {
        ".txt",
        ".json",
        ".xml",
        ".html",
        ".htm",
        ".csv",
        ".log",
        ".properties",
        ".md",
        ".yaml",
        ".yml",
        ".uri",
        ".svg",
        ".js",
        ".css",
    }
)
_SENSITIVE_PARAMETER_NAME: Final = re.compile(
    r"password|passwd|secret|token|cookie|authorization|api[_-]?key|email|address|postcode"
    r"|phone|first_?name|last_?name|customer",
    re.IGNORECASE,
)


@dataclass(slots=True)
class RewriteReport:
    rewritten: int = 0
    deleted: list[str] = field(default_factory=list)


def redact_json_value(value: Any, secrets: Iterable[str] | None = None) -> Any:
    """Redact every string in a parsed JSON document; values of sensitive parameters wholesale."""
    if isinstance(value, str):
        return redact_text(value, secrets)
    if isinstance(value, list):
        return [redact_json_value(item, secrets) for item in value]
    if isinstance(value, dict):
        name = value.get("name")
        if isinstance(name, str) and "value" in value and _SENSITIVE_PARAMETER_NAME.search(name):
            return {
                key: REDACTED if key == "value" else redact_json_value(item, secrets)
                for key, item in value.items()
            }
        return {key: redact_json_value(item, secrets) for key, item in value.items()}
    return value


def _replace(path: Path, data: str) -> bool:
    """Atomic rewrite; retried because Windows scanners can briefly lock fresh files."""
    temporary = path.with_name(f"{path.name}.tmp")
    for attempt in range(5):
        try:
            temporary.write_text(data, encoding="utf-8")
            temporary.replace(path)
        except PermissionError:
            time.sleep(0.2 * (attempt + 1))
        else:
            return True
    temporary.unlink(missing_ok=True)
    return False


def redact_allure_results(directory: Path, secrets: Iterable[str] | None = None) -> RewriteReport:
    """Rewrite all text and JSON files; delete trace/HAR/storage-state files and unreadable ones."""
    report = RewriteReport()
    if not directory.is_dir():
        return report
    secret_values = None if secrets is None else list(secrets)
    for removed in purge_forbidden_artifacts(directory):
        report.deleted.append(removed.name)
    for path in sorted(p for p in directory.iterdir() if p.is_file()):
        suffix = path.suffix.lower()
        if suffix not in _TEXT_SUFFIXES:
            continue
        try:
            raw = path.read_text(encoding="utf-8")
            if suffix == ".json":
                data = json.dumps(
                    redact_json_value(json.loads(raw), secret_values), ensure_ascii=False
                )
            else:
                data = redact_text(raw, secret_values)
        except OSError, UnicodeDecodeError, json.JSONDecodeError:
            path.unlink(missing_ok=True)
            report.deleted.append(path.name)
            continue
        if _replace(path, data):
            report.rewritten += 1
        else:
            path.unlink(missing_ok=True)
            report.deleted.append(path.name)
    return report
