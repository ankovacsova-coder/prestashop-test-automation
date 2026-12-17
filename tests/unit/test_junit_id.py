"""The `junit_id` Allure label equals the JUnit `classname::name` (R-EVID-03), and unsafe
parametrized ids of e-shop tests stop the run before the first test (R-ART-06)."""

import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from support.run_metadata import JUNIT_ID_LABEL
from support.triage import junit_id

ROOT = Path(__file__).resolve().parents[2]

INNER_INI = """[pytest]
addopts = -p no:cacheprovider --junitxml=test-results/junit.xml --alluredir=allure-results
junit_family = xunit2
"""

INNER_TEST = """
import pytest


def test_plain():
    assert False


@pytest.mark.parametrize("currency", ["CZK", "EUR"])
@pytest.mark.parametrize("language", ["en", "cs"])
def test_parametrized(language, currency):
    assert False


class TestGroup:
    @pytest.mark.parametrize("key", ["sweater"])
    def test_in_class(self, key):
        assert True
"""

UNSAFE_TEST = """
import pytest


@pytest.mark.parametrize("postcode", ["11000"])
def test_postcode(postcode):
    assert True
"""


def _run(work: Path, *args: str) -> subprocess.CompletedProcess[str]:
    (work / "conftest.py").write_text(
        'pytest_plugins = ["support.reporting_hooks"]\n', encoding="utf-8"
    )
    (work / "pytest.ini").write_text(INNER_INI, encoding="utf-8")
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")},
        "PYTHONPATH": str(ROOT),
    }
    return subprocess.run(
        [sys.executable, "-m", "pytest", *args],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _labels(allure_dir: Path) -> list[str]:
    found = []
    for path in allure_dir.glob("*-result.json"):
        result = json.loads(path.read_text(encoding="utf-8"))
        found += [lab["value"] for lab in result["labels"] if lab["name"] == JUNIT_ID_LABEL]
    return found


def test_label_matches_the_real_junit_xml(tmp_path: Path) -> None:
    test_file = tmp_path / "tests" / "ui" / "test_inner.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text(INNER_TEST, encoding="utf-8")
    result = _run(tmp_path, "tests/ui/test_inner.py")
    assert result.returncode == 1, result.stdout + result.stderr
    root = ET.parse(tmp_path / "test-results" / "junit.xml").getroot()
    from_junit = sorted(f"{c.get('classname')}::{c.get('name')}" for c in root.iter("testcase"))
    assert len(from_junit) == 6
    assert "tests.ui.test_inner.TestGroup::test_in_class[sweater]" in from_junit
    assert "tests.ui.test_inner::test_parametrized[en-CZK]" in from_junit
    assert sorted(_labels(tmp_path / "allure-results")) == from_junit


def test_label_honours_the_junit_prefix() -> None:
    assert (
        junit_id("tests/ui/test_a.py::T::test_b[x-1]", "pre")
        == "pre.tests.ui.test_a.T::test_b[x-1]"
    )
    assert junit_id("tests/api/test_a.py::test_b") == "tests.api.test_a::test_b"


@pytest.mark.parametrize("folder", ["ui", "api"])
def test_unsafe_store_test_id_stops_before_the_first_test(tmp_path: Path, folder: str) -> None:
    test_file = tmp_path / "tests" / folder / "test_bad.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text(UNSAFE_TEST, encoding="utf-8")
    result = _run(tmp_path, "-v", f"tests/{folder}/test_bad.py")
    output = result.stdout + result.stderr
    assert result.returncode == pytest.ExitCode.USAGE_ERROR, output
    assert f"tests/{folder}/test_bad.py::test_postcode" in output
    assert "11000" not in output
    assert " PASSED" not in output
