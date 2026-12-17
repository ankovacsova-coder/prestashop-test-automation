"""Fail-closed allowlist sanitizer (6.1, R-ART-09)."""

import json
from pathlib import Path
from typing import Any

import pytest

from config.settings import RUN_METADATA_FILE
from scripts.sanitize_allure_results import SanitizationError, main, sanitize

EMAIL = "jan.novak@example.com"
ADDRESS = "Testovaci 1"
PASSWORD = "Hunter2Secret!"
TOKEN = "0123456789abcdef0123456789abcdef"
COOKIE = "PrestaShop-a1b2c3=COOKIEVALUE123"
URL_WITH_QUERY = "https://shop.test/en/cart?token=QUERYSECRET&id=7"
PLANTED = (EMAIL, ADDRESS, PASSWORD, TOKEN, "COOKIEVALUE123", "QUERYSECRET")

METADATA: dict[str, Any] = {
    "started_at": "2026-01-01T10:00:00Z",
    "finished_at": "2026-01-01T10:05:00Z",
    "duration_seconds": 300.0,
    "run_url": "https://github.com/o/r/actions/runs/123",
    "trigger": "schedule",
    "suite": "nightly",
    "browser": "chromium",
    "environment_id": "training",
    "test_sha": "abc123def456",
}


def _result(name: str = "test_cart_add", status: str = "passed", **extra: Any) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "uuid": "u-1",
        "historyId": "hist-cart-add",
        "testCaseId": "case-cart-add",
        "name": name,
        "fullName": "tests.ui.test_cart#test_cart_add",
        "status": status,
        "start": 1000,
        "stop": 2500,
        "labels": [
            {"name": "tag", "value": "cart"},
            {"name": "tag", "value": "p1"},
            {"name": "tag", "value": "smoke"},
            {"name": "tag", "value": f"user-{EMAIL}"},
            {"name": "host", "value": "my-laptop"},
        ],
        "statusDetails": {
            "message": f"AssertionError: {EMAIL} {PASSWORD} {URL_WITH_QUERY}",
            "trace": f"Cookie: {COOKIE}\nstatic_token: '{TOKEN}'\nAddress {ADDRESS}",
        },
        "parameters": [
            {"name": "customer_email", "value": EMAIL},
            {"name": "address", "value": ADDRESS},
        ],
        "attachments": [{"name": "dump", "source": "x-attachment.txt", "type": "text/plain"}],
        "steps": [{"name": f"typed {PASSWORD}"}],
        "unknown_field": EMAIL,
    }
    raw.update(extra)
    return raw


def _write(directory: Path, results: list[dict[str, Any]], metadata: Any = METADATA) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for index, result in enumerate(results):
        (directory / f"{index}-result.json").write_text(json.dumps(result), encoding="utf-8")
    (directory / "x-attachment.txt").write_text(EMAIL, encoding="utf-8")
    if metadata is not None:
        (directory / RUN_METADATA_FILE).write_text(json.dumps(metadata), encoding="utf-8")
    return directory


def _read_all(output: Path) -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(output.iterdir()))


def test_planted_sensitive_values_are_absent(tmp_path: Path) -> None:
    source = _write(tmp_path / "job-a", [_result(), _result("test_fail", "failed")])
    output = tmp_path / "out"
    assert sanitize([source], output) == 2
    text = _read_all(output)
    for value in PLANTED:
        assert value not in text
    assert "my-laptop" not in text


def test_risk_area_and_stable_id_are_preserved(tmp_path: Path) -> None:
    source = _write(tmp_path / "job-a", [_result()])
    output = tmp_path / "out"
    sanitize([source], output)
    data = json.loads(next(output.iterdir()).read_text(encoding="utf-8"))
    tags = {label["value"] for label in data["labels"] if label["name"] == "tag"}
    assert tags == {"cart", "p1", "smoke"}
    assert data["historyId"] == "hist-cart-add"
    assert data["status"] == "passed"
    assert {"name": "environment", "value": "training"} in data["labels"]
    assert data["links"][0]["url"] == METADATA["run_url"]
    params = {p["name"]: p["value"] for p in data["parameters"]}
    assert params["duration_ms"] == "1500"
    assert params["test_sha"] == "abc123def456"
    assert all(p["excluded"] is True for p in data["parameters"])


def test_pipeline_fields_prefer_the_job_start(tmp_path: Path) -> None:
    metadata = {
        **METADATA,
        "pipeline_started_at": "2026-01-01T09:57:00Z",
        "pipeline_finished_at": "2026-01-01T10:05:00Z",
        "pipeline_duration_seconds": 480.0,
    }
    source = _write(tmp_path / "job-a", [_result()], metadata)
    output = tmp_path / "out"
    sanitize([source], output)
    data = json.loads(next(output.iterdir()).read_text(encoding="utf-8"))
    params = {p["name"]: p["value"] for p in data["parameters"]}
    assert params["pipeline_started_at"] == "2026-01-01T09:57:00Z"
    assert params["pipeline_duration_seconds"] == "480.0"


def _junit(value: str) -> dict[str, Any]:
    raw = _result("test_fail", "failed")
    raw["labels"] = [*raw["labels"], {"name": "junit_id", "value": value}]
    return raw


def test_event_identity_is_kept(tmp_path: Path) -> None:
    metadata = {**METADATA, "run_id": "123", "run_attempt": 2, "job": "nightly-ui"}
    source = _write(
        tmp_path / "nightly-ui", [_junit("tests.ui.test_cart::test_fail[en-CZK]")], metadata
    )
    output = tmp_path / "out"
    sanitize([source], output)
    data = json.loads(next(output.iterdir()).read_text(encoding="utf-8"))
    labels = {label["name"]: label["value"] for label in data["labels"] if label["name"] != "tag"}
    assert labels["junit_id"] == "tests.ui.test_cart::test_fail[en-CZK]"
    assert labels["job"] == "nightly-ui"
    params = {p["name"]: p["value"] for p in data["parameters"]}
    assert (params["run_id"], params["run_attempt"]) == ("123", "2")


def test_missing_attempt_stays_empty(tmp_path: Path) -> None:
    source = _write(tmp_path / "job-a", [_result()])
    output = tmp_path / "out"
    sanitize([source], output)
    data = json.loads(next(output.iterdir()).read_text(encoding="utf-8"))
    params = {p["name"]: p["value"] for p in data["parameters"]}
    assert params["run_attempt"] == ""
    assert not [label for label in data["labels"] if label["name"] == "junit_id"]


@pytest.mark.parametrize(
    "value",
    [
        "tests.ui.t::test_x[11000]",
        "tests.ui.t::test_x[a@b.cz]",
        "tests.ui.t::x[https://h/]",
        "no-separator",
    ],
    ids=["digits", "email", "url", "shape"],
)
def test_unsafe_junit_id_fails_closed(tmp_path: Path, value: str) -> None:
    source = _write(tmp_path / "job-a", [_junit(value)])
    with pytest.raises(SanitizationError, match="junit_id"):
        sanitize([source], tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_pipeline_fields_fall_back_to_the_pytest_times(tmp_path: Path) -> None:
    source = _write(tmp_path / "job-a", [_result()])
    output = tmp_path / "out"
    sanitize([source], output)
    data = json.loads(next(output.iterdir()).read_text(encoding="utf-8"))
    params = {p["name"]: p["value"] for p in data["parameters"]}
    assert params["pipeline_started_at"] == METADATA["started_at"]
    assert params["pipeline_duration_seconds"] == "300.0"


def test_unknown_fields_attachments_and_details_are_not_copied(tmp_path: Path) -> None:
    source = _write(tmp_path / "job-a", [_result()])
    output = tmp_path / "out"
    sanitize([source], output)
    data = json.loads(next(output.iterdir()).read_text(encoding="utf-8"))
    for key in ("attachments", "statusDetails", "steps", "unknown_field"):
        assert key not in data
    assert not any(p.name.endswith("attachment.txt") for p in output.iterdir())


def test_failed_result_is_awaiting_analysis(tmp_path: Path) -> None:
    source = _write(tmp_path / "job-a", [_result(status="failed")])
    output = tmp_path / "out"
    sanitize([source], output)
    data = json.loads(next(output.iterdir()).read_text(encoding="utf-8"))
    params = {p["name"]: p["value"] for p in data["parameters"]}
    assert params["failure_classification"] == "awaiting_analysis"


def test_retry_count_comes_from_duplicate_history_id(tmp_path: Path) -> None:
    source = _write(tmp_path / "job-a", [_result(status="failed"), _result(status="passed")])
    output = tmp_path / "out"
    sanitize([source], output)
    for path in output.iterdir():
        params = {p["name"]: p["value"] for p in json.loads(path.read_text("utf-8"))["parameters"]}
        assert params["retry_count"] == "1"


def test_jobs_stay_separate(tmp_path: Path) -> None:
    first = _write(tmp_path / "job-a", [_result()])
    second = _write(tmp_path / "job-b", [_result()])
    output = tmp_path / "out"
    assert sanitize([first, second], output) == 2
    names = sorted(p.name for p in output.iterdir())
    assert names[0].startswith("job-a-")
    assert names[1].startswith("job-b-")


@pytest.mark.parametrize(
    ("label", "mutate"),
    [
        ("unknown status", lambda r: r.update(status="exploded")),
        ("missing name", lambda r: r.pop("name")),
        ("bad timing", lambda r: r.update(start=5, stop=1)),
        ("no id", lambda r: (r.pop("historyId"), r.pop("testCaseId"))),
    ],
)
def test_invalid_result_fails_closed(tmp_path: Path, label: str, mutate: Any) -> None:
    raw = _result()
    mutate(raw)
    source = _write(tmp_path / "job-a", [raw])
    output = tmp_path / "out"
    with pytest.raises(SanitizationError):
        sanitize([source], output)
    assert not output.exists(), label
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith("sanitize-")] == []


def test_broken_json_fails_closed(tmp_path: Path) -> None:
    source = _write(tmp_path / "job-a", [_result()])
    (source / "9-result.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(SanitizationError):
        sanitize([source], tmp_path / "out")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    "metadata",
    [
        None,
        {**METADATA, "environment_id": "production"},
        {**METADATA, "run_url": "http://insecure/run"},
        {**METADATA, "run_url": "https://github.com/o/r/actions/runs/1?token=abc"},
    ],
)
def test_bad_metadata_fails_closed(tmp_path: Path, metadata: Any) -> None:
    source = _write(tmp_path / "job-a", [_result()], metadata)
    with pytest.raises(SanitizationError):
        sanitize([source], tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_no_results_and_missing_input_fail_closed(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / RUN_METADATA_FILE).write_text(json.dumps(METADATA), encoding="utf-8")
    with pytest.raises(SanitizationError):
        sanitize([empty], tmp_path / "out")
    with pytest.raises(SanitizationError):
        sanitize([tmp_path / "missing"], tmp_path / "out")


def test_leak_in_output_fails_closed(tmp_path: Path) -> None:
    metadata = {**METADATA, "trigger": f"password={PASSWORD}"}
    source = _write(tmp_path / "job-a", [_result()], metadata)
    with pytest.raises(SanitizationError):
        sanitize([source], tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_non_empty_output_is_not_overwritten(tmp_path: Path) -> None:
    source = _write(tmp_path / "job-a", [_result()])
    output = tmp_path / "out"
    output.mkdir()
    (output / "keep.txt").write_text("x", encoding="utf-8")
    with pytest.raises(SanitizationError):
        sanitize([source], output)
    assert (output / "keep.txt").exists()


def test_cli_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = _write(tmp_path / "job-a", [_result()])
    assert main(["--input", str(source), "--output", str(tmp_path / "ok")]) == 0
    assert main(["--input", str(tmp_path / "nope"), "--output", str(tmp_path / "bad")]) == 1
    assert "nothing published" in capsys.readouterr().err
    assert not (tmp_path / "bad").exists()
