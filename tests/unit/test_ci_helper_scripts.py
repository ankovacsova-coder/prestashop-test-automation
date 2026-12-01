"""Reporting-policy export (R-REP-01) and diagnostic input validation (4.4, R-STATE-04)."""

from pathlib import Path

import pytest

from config.reporting_policy import POLICIES
from scripts import check_marker_expression as markers
from scripts import export_reporting_policy as export

MARKERS = markers.registered_markers()


@pytest.mark.parametrize("suite", sorted(POLICIES))
def test_export_writes_only_policy_values(
    suite: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(target))
    assert export.main(["--suite", suite]) == 0
    values = dict(line.split("=", 1) for line in target.read_text(encoding="utf-8").splitlines())
    policy = POLICIES[suite]
    assert values["metadata_retention_days"] == str(policy.metadata_retention_days)
    assert values["detailed_artifact_retention_days"] == str(
        policy.detailed_artifact_retention_days
    )
    assert values["notification_mode"] == policy.notification_mode.value
    assert "trace" not in values["failure_artifact_types"]
    assert set(values) == set(export.policy_outputs(policy))


def test_diagnostic_has_no_history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(target))
    export.main(["--suite", "diagnostic"])
    assert "history_retention_days=\n" in target.read_text(encoding="utf-8")


def test_unknown_suite_exits_non_zero_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(target))
    assert export.main(["--suite", "nope"]) == 2
    assert not target.exists()
    assert "Unknown suite" in capsys.readouterr().err


# --- marker expression -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "expression",
    [
        "smoke",
        "catalog and p1",
        "(smoke or regression) and not quarantine",
        "not api",
        "cart or (p1 and not p2)",
    ],
)
def test_valid_expressions(expression: str) -> None:
    markers.validate_marker_expression(expression, MARKERS)


@pytest.mark.parametrize(
    "expression",
    [
        "",
        "   ",
        "registration",
        "smoke or order_confirmation",
        "unknown_marker",
        "smoke and",
        "and smoke",
        "smoke smoke",
        "(smoke",
        "smoke)",
        "()",
        "smoke; rm -rf /",
        "smoke $(id)",
        "smoke `id`",
        "a" * 300,
        "not not",
    ],
)
def test_invalid_expressions(expression: str) -> None:
    with pytest.raises(markers.InvalidInputError):
        markers.validate_marker_expression(expression, MARKERS)


def test_registered_markers_come_from_pytest_ini() -> None:
    assert {"smoke", "regression", "p1", "registration", "order_confirmation"} <= MARKERS


@pytest.mark.parametrize("browser", ["chromium", "firefox", "webkit"])
def test_valid_browsers(browser: str) -> None:
    markers.validate_browser(browser)


def test_invalid_browser() -> None:
    with pytest.raises(markers.InvalidInputError):
        markers.validate_browser("chromium; id")


def test_main_never_echoes_the_input(capsys: pytest.CaptureFixture[str]) -> None:
    payload = "smoke $(echo LEAKME)"
    env = {"MARKER_EXPRESSION": payload, "BROWSER": "chromium"}
    assert markers.main([], env) == 2
    assert "LEAKME" not in capsys.readouterr().err
    assert markers.main([], {"MARKER_EXPRESSION": "smoke", "BROWSER": "chromium"}) == 0
