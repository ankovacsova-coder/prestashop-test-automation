"""History retention from the reporting policy (R-REP-01, R-REP-03)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from config.reporting_policy import get_policy
from scripts.prune_allure_history import (
    FAILURE_EVENTS_FILE,
    HISTORY_FILE,
    PIPELINE_RUNS_FILE,
    PruneError,
    main,
    prune,
)

NOW = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
RETENTION = timedelta(days=get_policy("nightly").history_retention_days or 0)


def _ms(when: datetime) -> int:
    return int(when.timestamp() * 1000)


def _iso(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def _write(path: Path, records: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


def _lines(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_old_records_are_removed_and_recent_ones_kept(tmp_path: Path) -> None:
    old = NOW - RETENTION - timedelta(hours=1)
    recent = NOW - RETENTION + timedelta(hours=1)
    suite_dir = tmp_path / "nightly"
    _write(
        suite_dir / HISTORY_FILE,
        [{"uuid": "old", "timestamp": _ms(old)}, {"uuid": "new", "timestamp": _ms(recent)}],
    )
    _write(
        suite_dir / PIPELINE_RUNS_FILE,
        [
            {"ci_run": "old", "pipeline_finished_at": _iso(old)},
            {"ci_run": "new", "pipeline_finished_at": _iso(recent)},
        ],
    )
    _write(
        suite_dir / FAILURE_EVENTS_FILE,
        [{"junit_id": "old", "t0": _iso(old)}, {"junit_id": "new", "t0": _iso(recent)}],
    )

    removed = prune("nightly", tmp_path, NOW)

    assert removed == {HISTORY_FILE: 1, PIPELINE_RUNS_FILE: 1, FAILURE_EVENTS_FILE: 1}
    assert [r["uuid"] for r in _lines(suite_dir / HISTORY_FILE)] == ["new"]
    assert [r["ci_run"] for r in _lines(suite_dir / PIPELINE_RUNS_FILE)] == ["new"]
    assert [r["junit_id"] for r in _lines(suite_dir / FAILURE_EVENTS_FILE)] == ["new"]


def test_missing_files_are_not_an_error(tmp_path: Path) -> None:
    assert prune("pr_smoke", tmp_path, NOW) == {
        HISTORY_FILE: 0,
        PIPELINE_RUNS_FILE: 0,
        FAILURE_EVENTS_FILE: 0,
    }


def test_diagnostic_suite_is_refused(tmp_path: Path) -> None:
    with pytest.raises(PruneError, match="no dashboard history"):
        prune("diagnostic", tmp_path, NOW)


def test_unknown_suite_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unknown suite"):
        prune("staging", tmp_path, NOW)


@pytest.mark.parametrize(
    ("file_name", "line"),
    [
        (HISTORY_FILE, "not json"),
        (HISTORY_FILE, json.dumps({"uuid": "x"})),
        (PIPELINE_RUNS_FILE, json.dumps({"pipeline_finished_at": "2026-01-01T10:00:00"})),
        (PIPELINE_RUNS_FILE, json.dumps(["list"])),
    ],
)
def test_malformed_line_fails_and_leaves_file_unchanged(
    tmp_path: Path, file_name: str, line: str
) -> None:
    path = tmp_path / "nightly" / file_name
    path.parent.mkdir(parents=True)
    content = line + "\n"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(PruneError, match="malformed"):
        prune("nightly", tmp_path, NOW)
    assert path.read_text(encoding="utf-8") == content


def test_cli_returns_non_zero_for_diagnostic(tmp_path: Path) -> None:
    assert main(["--suite", "diagnostic", "--history-dir", str(tmp_path)]) == 1


def test_cli_prunes_with_explicit_now(tmp_path: Path) -> None:
    old = NOW - RETENTION - timedelta(days=1)
    _write(tmp_path / "nightly" / HISTORY_FILE, [{"uuid": "old", "timestamp": _ms(old)}])

    code = main(["--suite", "nightly", "--history-dir", str(tmp_path), "--now", NOW.isoformat()])

    assert code == 0
    assert (tmp_path / "nightly" / HISTORY_FILE).read_text(encoding="utf-8") == ""
