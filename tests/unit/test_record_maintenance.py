"""Maintenance records (R-EVID-02, R-EVID-03): validation, CLI, versioned data file."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from scripts.record_maintenance import main
from support.data_files import load_schema
from support.maintenance import (
    DECISIONS,
    MAINTENANCE_FILE,
    MaintenanceError,
    load_records,
    validate_record,
)

TEST_ID = "tests.ui.test_cart::test_add_product_to_cart[chromium]"
NOW = datetime(2026, 7, 15, 9, 0, tzinfo=UTC)


def _record(**changes: Any) -> dict[str, Any]:
    return {"month": "2026-07", "junit_id": TEST_ID, "minutes": 30, "decision": "fixed"} | changes


def test_cli_appends_a_valid_record_with_the_current_month(tmp_path: Path) -> None:
    target = tmp_path / "maintenance.jsonl"

    code = main(
        [
            "--junit-id",
            f" {TEST_ID} ",
            "--minutes",
            "25",
            "--decision",
            "moved",
            "--file",
            str(target),
        ],
        now=NOW,
    )

    assert code == 0
    assert load_records(target) == [_record(minutes=25, decision="moved")]
    assert json.loads(target.read_text(encoding="utf-8")) == _record(minutes=25, decision="moved")


def test_cli_rejects_without_writing(tmp_path: Path) -> None:
    target = tmp_path / "maintenance.jsonl"

    code = main(
        [
            "--junit-id",
            "not a test id",
            "--minutes",
            "5",
            "--decision",
            "kept",
            "--file",
            str(target),
        ]
    )

    assert code == 1
    assert not target.exists()


def test_cli_refuses_to_append_to_an_invalid_file(tmp_path: Path) -> None:
    target = tmp_path / "maintenance.jsonl"
    target.write_text('{"month": "2026-07"}\n', encoding="utf-8")

    code = main(
        ["--junit-id", TEST_ID, "--minutes", "5", "--decision", "kept", "--file", str(target)]
    )

    assert code == 1
    assert target.read_text(encoding="utf-8") == '{"month": "2026-07"}\n'


@pytest.mark.parametrize(
    "record",
    [
        _record(month="2026-13"),
        _record(month="07/2026"),
        _record(minutes=0),
        _record(minutes=True),
        _record(minutes="30"),
        _record(decision="deleted"),
        _record(junit_id="tests.ui.test_cart::test add"),
        _record(note="flaky locator"),
        {"month": "2026-07", "junit_id": TEST_ID, "minutes": 30},
    ],
)
def test_invalid_records_are_rejected_by_both_the_script_and_the_schema(
    record: dict[str, Any],
) -> None:
    with pytest.raises(MaintenanceError):
        validate_record(record)
    assert list(Draft202012Validator(load_schema("maintenance-records")).iter_errors(record))


def test_schema_and_script_agree_on_decisions() -> None:
    schema = load_schema("maintenance-records")

    assert tuple(schema["properties"]["decision"]["enum"]) == DECISIONS
    Draft202012Validator.check_schema(schema)


def test_versioned_maintenance_file_is_valid() -> None:
    schema = Draft202012Validator(load_schema("maintenance-records"))
    lines = [line for line in MAINTENANCE_FILE.read_text(encoding="utf-8").splitlines() if line]

    assert len(load_records()) == len(lines)
    for line in lines:
        assert not list(schema.iter_errors(json.loads(line)))
