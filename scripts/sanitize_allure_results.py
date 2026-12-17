"""Fail-closed allowlist sanitizer for Allure results (6.1, R-ART-09, R-REP).

Builds NEW result objects from allowlisted fields only. Attachments, statusDetails, parameters,
steps and every unknown field are never copied. Any problem stops the run with a non-zero exit
code and leaves no output directory.

Usage: python -m scripts.sanitize_allure_results --input allure-results [--input ...]
       [--output allure-dashboard-results]
"""

import argparse
import json
import shutil
import sys
import tempfile
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from config.environments import TRAINING
from config.settings import ALLURE_DASHBOARD_DIR, ALLURE_RESULTS_DIR, RUN_METADATA_FILE
from support.redaction import find_leaks, redact_text, strip_query, unsafe_identifier
from support.run_metadata import JUNIT_ID_LABEL

AREA_TAGS: Final = frozenset(
    {
        "catalog",
        "cart",
        "checkout",
        "login",
        "registration",
        "account",
        "order_confirmation",
        "localization",
        "api",
    }
)
PRIORITY_TAGS: Final = frozenset({"p1", "p2"})
SUITE_TAGS: Final = frozenset({"smoke", "regression"})
ALLOWED_TAGS: Final = AREA_TAGS | PRIORITY_TAGS | SUITE_TAGS
ALLOWED_STATUSES: Final = frozenset({"passed", "failed", "broken", "skipped"})
FAILURE_CLASSIFICATION: Final = "awaiting_analysis"
_METADATA_FIELDS: Final = {
    "test_sha": ("test_sha",),
    "pipeline_started_at": ("pipeline_started_at", "started_at"),
    "pipeline_finished_at": ("pipeline_finished_at", "finished_at"),
    "pipeline_duration_seconds": ("pipeline_duration_seconds", "duration_seconds"),
    "trigger": ("trigger",),
    "run_id": ("run_id",),
    "run_attempt": ("run_attempt",),
}


def _metadata_value(metadata: dict[str, Any], keys: tuple[str, ...]) -> Any:
    return next((metadata[key] for key in keys if metadata.get(key) is not None), None)


class SanitizationError(Exception):
    """Any condition that must stop publication (fail closed)."""


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SanitizationError(f"{path.name}: not readable JSON") from error


def _load_metadata(directory: Path) -> dict[str, Any]:
    path = directory / RUN_METADATA_FILE
    if not path.is_file():
        raise SanitizationError(f"{directory.name}: {RUN_METADATA_FILE} is missing")
    data = _load_json(path)
    if not isinstance(data, dict):
        raise SanitizationError(f"{directory.name}: {RUN_METADATA_FILE} is not an object")
    if data.get("environment_id") != TRAINING.name:
        raise SanitizationError(f"{directory.name}: environment is not {TRAINING.name!r}")
    run_url = data.get("run_url")
    if run_url is not None and (
        not isinstance(run_url, str)
        or not run_url.startswith("https://")
        or strip_query(run_url) != run_url
    ):
        raise SanitizationError(f"{directory.name}: CI run link is invalid")
    return data


def _tags(raw: dict[str, Any], source: str) -> list[str]:
    labels = raw.get("labels", [])
    if not isinstance(labels, list):
        raise SanitizationError(f"{source}: labels are not a list")
    return sorted(
        {
            str(label["value"])
            for label in labels
            if isinstance(label, dict)
            and label.get("name") == "tag"
            and label.get("value") in ALLOWED_TAGS
        }
    )


def _junit_id(raw: dict[str, Any], source: str) -> str | None:
    """The single `junit_id` label (R-EVID-03); None for results written before it existed."""
    values = {
        label.get("value")
        for label in raw.get("labels", [])
        if isinstance(label, dict) and label.get("name") == JUNIT_ID_LABEL
    }
    if not values:
        return None
    value = values.pop()
    if values or not isinstance(value, str) or "::" not in value or unsafe_identifier(value):
        raise SanitizationError(f"{source}: {JUNIT_ID_LABEL} label is invalid")
    return value


def sanitize_result(
    raw: Any, metadata: dict[str, Any], job: str, retries: int, source: str
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise SanitizationError(f"{source}: result is not an object")
    name = raw.get("name")
    if not isinstance(name, str) or not name:
        raise SanitizationError(f"{source}: name is missing")
    status = raw.get("status")
    if status not in ALLOWED_STATUSES:
        raise SanitizationError(f"{source}: unknown status")
    start, stop = raw.get("start"), raw.get("stop")
    if not (isinstance(start, int) and isinstance(stop, int) and stop >= start):
        raise SanitizationError(f"{source}: timing is invalid")
    history_id = raw.get("historyId")
    test_id = history_id if isinstance(history_id, str) and history_id else raw.get("testCaseId")
    if not isinstance(test_id, str) or not test_id:
        raise SanitizationError(f"{source}: stable test id is missing")

    labels = [{"name": "tag", "value": tag} for tag in _tags(raw, source)]
    labels += [
        {"name": "suite", "value": str(metadata.get("suite") or "unset")},
        {"name": "environment", "value": TRAINING.name},
        {"name": "job", "value": job},
    ]
    browser = metadata.get("browser")
    if isinstance(browser, str) and browser:
        labels.append({"name": "browser", "value": browser})
    identity = _junit_id(raw, source)
    if identity:
        labels.append({"name": JUNIT_ID_LABEL, "value": identity})

    params: dict[str, Any] = {
        "duration_ms": stop - start,
        "retry_count": retries,
        "failure_classification": (
            FAILURE_CLASSIFICATION if status in {"failed", "broken"} else "none"
        ),
        **{name: _metadata_value(metadata, keys) for name, keys in _METADATA_FIELDS.items()},
    }
    result: dict[str, Any] = {
        "uuid": test_id,
        "historyId": test_id,
        "testCaseId": test_id,
        "name": redact_text(name),
        "fullName": redact_text(name),
        "status": status,
        "start": start,
        "stop": stop,
        "labels": labels,
        # Run-varying values are excluded from the Allure 3 test identity; otherwise every run
        # would appear as a new test and history, retries and trends would break.
        "parameters": [
            {"name": key, "value": "" if value is None else str(value), "excluded": True}
            for key, value in params.items()
        ],
        "links": [],
    }
    run_url = metadata.get("run_url")
    if run_url:
        result["links"] = [{"name": "CI run", "type": "link", "url": run_url}]
    return result


def sanitize_directory(directory: Path, output: Path) -> int:
    if not directory.is_dir():
        raise SanitizationError(f"{directory.name}: input directory does not exist")
    metadata = _load_metadata(directory)
    files = sorted(directory.glob("*-result.json"))
    if not files:
        raise SanitizationError(f"{directory.name}: no results found")
    raws = [(path, _load_json(path)) for path in files]
    counts = Counter(
        raw.get("historyId") for _, raw in raws if isinstance(raw, dict) and raw.get("historyId")
    )
    for index, (path, raw) in enumerate(raws):
        history_id = raw.get("historyId") if isinstance(raw, dict) else None
        retries = max(counts[history_id] - 1, 0) if history_id else 0
        result = sanitize_result(raw, metadata, directory.name, retries, path.name)
        result["uuid"] = f"{result['historyId']}-{index}"
        text = json.dumps(result, indent=2, ensure_ascii=False)
        leaks = find_leaks(text)
        if leaks:
            raise SanitizationError(f"{path.name}: sanitized output still leaks {leaks}")
        (output / f"{directory.name}-{index:04d}-result.json").write_text(text, encoding="utf-8")
    return len(raws)


def sanitize(inputs: Sequence[Path], output: Path) -> int:
    if not inputs:
        raise SanitizationError("no input directories given")
    if output.exists() and any(output.iterdir()):
        raise SanitizationError(f"{output.name}: output exists and is not empty")
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="sanitize-", dir=output.parent))
    try:
        total = sum(sanitize_directory(directory, staging) for directory in inputs)
        if output.exists():
            output.rmdir()
        staging.rename(output)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return total


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", action="append", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=Path(ALLURE_DASHBOARD_DIR))
    args = parser.parse_args(argv)
    inputs: list[Path] = args.input or [Path(ALLURE_RESULTS_DIR)]
    try:
        total = sanitize(inputs, args.output)
    except SanitizationError as error:
        print(f"sanitization failed, nothing published: {error}", file=sys.stderr)
        return 1
    print(f"sanitized {total} result(s) into {args.output.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
