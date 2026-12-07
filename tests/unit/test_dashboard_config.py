"""Allure Report 3 setup: exact pin, config, Node version (stage 7, R-REP-03)."""

import json
import re

from config.settings import PROJECT_ROOT

ALLURE_VERSION = "3.33.0"


def test_package_json_pins_allure_exactly() -> None:
    manifest = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))

    assert manifest["private"] is True
    assert manifest["devDependencies"] == {"allure": ALLURE_VERSION}
    assert "dependencies" not in manifest


def test_lock_file_resolves_the_pinned_version() -> None:
    lock = json.loads((PROJECT_ROOT / "package-lock.json").read_text(encoding="utf-8"))

    assert lock["packages"][""]["devDependencies"] == {"allure": ALLURE_VERSION}
    assert lock["packages"]["node_modules/allure"]["version"] == ALLURE_VERSION


def test_node_version_comes_from_the_existing_nvmrc() -> None:
    manifest = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
    nvmrc = (PROJECT_ROOT / ".nvmrc").read_text(encoding="utf-8").strip()
    minimum = re.fullmatch(r">=(\d+)\.\d+\.\d+", manifest["engines"]["node"])

    assert minimum is not None
    assert int(nvmrc) >= int(minimum.group(1))


def test_allurerc_keeps_history_per_suite_and_no_single_file() -> None:
    config = (PROJECT_ROOT / "allurerc.mjs").read_text(encoding="utf-8")

    assert "name:" in config
    assert "historyPath: `${siteDir}/dashboard-history/${suite}/history.jsonl`" in config
    assert "output: `${siteDir}/reports/${suite}`" in config
    assert "singleFile: false" in config
