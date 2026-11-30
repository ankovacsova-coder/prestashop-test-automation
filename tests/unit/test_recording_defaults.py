"""R-ART-01: recording artifacts are globally off."""

import configparser
from pathlib import Path

import pytest

from config import settings as cfg

PYTEST_INI = Path(__file__).resolve().parents[2] / "pytest.ini"


def _addopts() -> list[str]:
    parser = configparser.ConfigParser()
    parser.read(PYTEST_INI, encoding="utf-8")
    return parser["pytest"]["addopts"].split()


@pytest.mark.parametrize("option", ["--screenshot=off", "--video=off", "--tracing=off"])
def test_pytest_ini_switches_recording_off(option: str) -> None:
    assert option in _addopts()


def test_settings_keep_recording_off() -> None:
    assert cfg.RECORDING_ARTIFACTS_ENABLED is False


def test_ui_runs_in_chromium_with_the_agreed_viewport() -> None:
    assert cfg.DEFAULT_BROWSER == "chromium"
    assert (cfg.VIEWPORT_WIDTH, cfg.VIEWPORT_HEIGHT) == (1280, 720)
    assert not any(option.startswith(("-n", "--numprocesses")) for option in _addopts())
