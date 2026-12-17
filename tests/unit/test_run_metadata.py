"""Run metadata (5.6) contains only allowlisted fields and no secrets."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from support.run_metadata import (
    MetadataLeakError,
    build_run_metadata,
    ci_run_url,
    event_identity,
    render_summary,
    retry_classification,
    write_run_metadata,
)


def _build(environ: dict[str, str], **override: Any) -> dict[str, Any]:
    args: dict[str, Any] = {
        "started_at": datetime(2026, 1, 1, 10, 0, tzinfo=UTC),
        "finished_at": datetime(2026, 1, 1, 10, 2, 30, tzinfo=UTC),
        "suite": "nightly",
        "marker_expression": "smoke",
        "worker_count": 1,
        "browser_name": "chromium",
        "browser_version": "140.0",
        "exit_status": 1,
        "test_sha": "abc123",
        "test_ref": "main",
        "environ": environ,
    }
    args.update(override)
    return build_run_metadata(**args)


def test_metadata_fields() -> None:
    data = _build(
        {
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_REPOSITORY": "o/r",
            "GITHUB_RUN_ID": "42",
            "GITHUB_EVENT_NAME": "schedule",
        }
    )
    assert data["outcome"] == "failed"
    assert data["duration_seconds"] == 150.0
    assert data["run_url"] == "https://github.com/o/r/actions/runs/42"
    assert data["trigger"] == "schedule"
    assert data["environment_id"] == "training"
    assert data["started_at"] == "2026-01-01T10:00:00Z"


def test_local_run_has_no_ci_link() -> None:
    assert ci_run_url({}) is None
    assert _build({})["trigger"] == "local"


def test_retry_classification_is_allowlisted() -> None:
    assert retry_classification({"RETRY_CLASSIFICATION": "not_eligible"}) == "not_eligible"
    assert retry_classification({"RETRY_CLASSIFICATION": "x@y.cz"}) == "none"


def test_event_identity_is_recorded_and_never_guessed() -> None:
    data = _build({"GITHUB_RUN_ID": "42", "GITHUB_RUN_ATTEMPT": "2", "GITHUB_JOB": "nightly-ui"})
    assert (data["run_id"], data["run_attempt"], data["job"]) == ("42", 2, "nightly-ui")
    local = _build({})
    assert (local["run_id"], local["run_attempt"], local["job"]) == (None, None, None)
    odd = event_identity({"GITHUB_RUN_ID": "4x", "GITHUB_RUN_ATTEMPT": "0", "GITHUB_JOB": "a b"})
    assert odd == {"run_id": None, "run_attempt": None, "job": None}


def test_secrets_in_environment_are_not_copied() -> None:
    data = _build({"PRESTASHOP_READ_API_KEY": "FAKEKEY0123456789", "GITHUB_TOKEN": "ghs_abc"})
    text = json.dumps(data)
    assert "FAKEKEY0123456789" not in text
    assert "ghs_abc" not in text


def test_write_refuses_leaks(tmp_path: Path) -> None:
    target = tmp_path / "run-metadata.json"
    with pytest.raises(MetadataLeakError):
        write_run_metadata(target, {**_build({}), "test_ref": "user@example.com"})
    assert not target.exists()


def test_write_and_summary(tmp_path: Path) -> None:
    data = _build({})
    target = tmp_path / "run-metadata.json"
    write_run_metadata(target, data)
    assert json.loads(target.read_text(encoding="utf-8")) == data
    assert "| Outcome | failed |" in render_summary(data)
    assert "| Pipeline duration | 150.0 s |" in render_summary(data)


def test_pipeline_start_comes_from_the_job_start_variable() -> None:
    data = _build({"PIPELINE_STARTED_AT": "2026-01-01T09:57:00Z"})
    assert data["pipeline_started_at"] == "2026-01-01T09:57:00Z"
    assert data["pipeline_finished_at"] == "2026-01-01T10:02:30Z"
    assert data["pipeline_duration_seconds"] == 330.0
    assert data["started_at"] == "2026-01-01T10:00:00Z"


@pytest.mark.parametrize(
    "value",
    ["", "yesterday", "2026-01-01 09:57:00", "2026-13-01T09:57:00Z", "2026-01-01T11:00:00Z"],
)
def test_pipeline_start_falls_back_to_the_pytest_start(value: str) -> None:
    data = _build({"PIPELINE_STARTED_AT": value})
    assert data["pipeline_started_at"] == "2026-01-01T10:00:00Z"
    assert data["pipeline_duration_seconds"] == 150.0
