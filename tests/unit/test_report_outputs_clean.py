"""Raw JUnit XML, pytest-html and allure-results are public artifacts; prove they are clean.

An inner pytest run fails on purpose after planting a fake API key, a Basic-auth header, a cookie,
an email, a registered personal address and a URL with a query string into the failure message,
captured output, parameters and attachments.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FAKE_KEY = "FAKEKEY0123456789ABCDEF"
EMAIL = "jan.novak@example.com"
ADDRESS = "Testovaci 1"
COOKIE_VALUE = "SESSIONCOOKIEVALUE42"
QUERY_SECRET = "QUERYSECRET77"
META_SECRET = "METASECRET88"
PLANTED = (FAKE_KEY, EMAIL, ADDRESS, COOKIE_VALUE, QUERY_SECRET, META_SECRET)

INNER_CONFTEST = """
pytest_plugins = ["support.reporting_hooks"]
"""

INNER_INI = """[pytest]
addopts = -p no:cacheprovider --junitxml=test-results/junit.xml --html=test-results/report.html
    --self-contained-html --alluredir=allure-results --allure-no-capture
junit_family = xunit2
junit_logging = no
"""

INNER_TEST = f'''
import base64
import allure
import pytest
from support.redaction import register_personal_value

BASIC = base64.b64encode(b"{FAKE_KEY}:").decode()
LEAK = (
    "key {FAKE_KEY} Authorization: Basic " + BASIC + " Cookie: sid={COOKIE_VALUE} "
    "mail {EMAIL} at {ADDRESS} url https://shop.test/en/cart?token={QUERY_SECRET}"
)


@pytest.mark.parametrize("customer_email", ["{EMAIL}"], ids=["case"])
def test_planted(customer_email):
    register_personal_value("{ADDRESS}")
    print(LEAK)
    allure.attach(LEAK, name="dump", attachment_type=allure.attachment_type.TEXT)
    with allure.step(LEAK):
        pass
    assert False, LEAK
'''


@pytest.fixture(scope="module")
def inner_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    work = tmp_path_factory.mktemp("inner")
    (work / "conftest.py").write_text(INNER_CONFTEST, encoding="utf-8")
    (work / "pytest.ini").write_text(INNER_INI, encoding="utf-8")
    (work / "test_inner.py").write_text(INNER_TEST, encoding="utf-8")
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")},
        "PYTHONPATH": str(ROOT),
        "PRESTASHOP_READ_API_KEY": FAKE_KEY,
        "TEST_SUITE": "nightly",
        "GITHUB_TOKEN": "ghs_FAKEGITHUBTOKEN",
    }
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "test_inner.py", "--metadata", "leak", META_SECRET],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    for value in PLANTED:
        assert value not in result.stdout, "console output leaks"
    return work


def _files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file()]


def test_junit_xml_is_clean(inner_run: Path) -> None:
    text = (inner_run / "test-results" / "junit.xml").read_text(encoding="utf-8")
    assert "test_planted" in text
    for value in PLANTED:
        assert value not in text


def test_pytest_html_is_clean_including_environment_table(inner_run: Path) -> None:
    text = (inner_run / "test-results" / "report.html").read_text(encoding="utf-8")
    assert "test_planted" in text
    for value in (*PLANTED, "ghs_FAKEGITHUBTOKEN"):
        assert value not in text


def test_raw_allure_results_are_clean(inner_run: Path) -> None:
    files = _files(inner_run / "allure-results")
    assert any(p.name.endswith("-result.json") for p in files)
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        for value in PLANTED:
            assert value not in text, f"{path.name} leaks"


def test_allure_status_details_and_parameters_are_redacted(inner_run: Path) -> None:
    result_file = next((inner_run / "allure-results").glob("*-result.json"))
    data = json.loads(result_file.read_text(encoding="utf-8"))
    assert "[REDACTED]" in data["statusDetails"]["message"]
    for parameter in data.get("parameters", []):
        assert EMAIL not in parameter["value"]


def test_run_metadata_is_written_without_secrets(inner_run: Path) -> None:
    for path in (
        inner_run / "test-results" / "run-metadata.json",
        inner_run / "allure-results" / "run-metadata.json",
    ):
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
        assert data["outcome"] == "failed"
        assert data["environment_id"] == "training"
        assert data["suite"] == "nightly"
        for value in (*PLANTED, "ghs_FAKEGITHUBTOKEN"):
            assert value not in text


def test_no_trace_or_forbidden_files_exist(inner_run: Path) -> None:
    names = [p.name.lower() for p in _files(inner_run)]
    assert not any("trace" in n or n.endswith((".zip", ".har")) for n in names)
