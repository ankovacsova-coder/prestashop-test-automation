"""Artifact policy: routing by marker, suite source, trace guards (R-ART-01/03/04, R-REP-01)."""

import ast
import configparser
import re
from pathlib import Path

import pytest

from config.reporting_policy import POLICIES, ArtifactType
from support.artifact_policy import (
    ArtifactMode,
    allowed_failure_artifacts,
    artifact_mode,
    current_suite,
    forbidden_artifact_files,
    is_public_url,
    purge_forbidden_artifacts,
)

ROOT = Path(__file__).resolve().parents[2]
TEST_FILES = {
    "cart": ROOT / "tests" / "ui" / "test_cart.py",
    "catalog": ROOT / "tests" / "ui" / "test_catalog_search.py",
    "checkout": ROOT / "tests" / "ui" / "test_checkout.py",
}


def _module_markers(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Attribute)
            and node.value.attr == "mark"
        ):
            names.add(node.attr)
    return names


@pytest.mark.parametrize(
    "marker", ["login", "registration", "account", "checkout", "order_confirmation"]
)
@pytest.mark.parametrize("extra", [[], ["catalog"], ["cart"], ["cart", "catalog"]])
def test_sensitive_marker_always_wins(marker: str, extra: list[str]) -> None:
    assert artifact_mode([*extra, marker, "p1"]) is ArtifactMode.SENSITIVE


@pytest.mark.parametrize("markers", [["catalog"], ["cart", "p1", "smoke"]])
def test_catalog_and_cart_are_non_sensitive(markers: list[str]) -> None:
    assert artifact_mode(markers) is ArtifactMode.NON_SENSITIVE


def test_other_tests_get_no_failure_artifacts_mode() -> None:
    assert artifact_mode(["api", "p2"]) is ArtifactMode.NONE


def test_existing_ui_tests_are_routed_by_their_markers() -> None:
    assert artifact_mode(_module_markers(TEST_FILES["cart"])) is ArtifactMode.NON_SENSITIVE
    assert artifact_mode(_module_markers(TEST_FILES["catalog"])) is ArtifactMode.NON_SENSITIVE
    assert artifact_mode(_module_markers(TEST_FILES["checkout"])) is ArtifactMode.SENSITIVE


@pytest.mark.parametrize("value", [None, "", "unknown", "NIGHTLY "])
def test_unset_or_unknown_suite_keeps_no_artifacts(value: str | None) -> None:
    environ = {} if value is None else {"TEST_SUITE": value}
    suite = current_suite(environ)
    assert suite is None
    assert allowed_failure_artifacts(suite) == frozenset()


@pytest.mark.parametrize("suite", sorted(POLICIES))
def test_allowed_types_come_from_reporting_policy(suite: str) -> None:
    assert current_suite({"TEST_SUITE": suite}) == suite
    assert allowed_failure_artifacts(suite) == POLICIES[suite].failure_artifact_types


def test_trace_is_not_an_artifact_type() -> None:
    assert "trace" not in {member.value for member in ArtifactType}
    assert not any("trace" in name.lower() for name in ArtifactType.__members__)


def test_tracing_stays_off_in_pytest_ini() -> None:
    parser = configparser.ConfigParser()
    parser.read(ROOT / "pytest.ini", encoding="utf-8")
    addopts = parser["pytest"]["addopts"].split()
    assert "--tracing=off" in addopts
    assert not any(
        option.startswith("--tracing") and option != "--tracing=off" for option in addopts
    )
    assert "--showlocals" not in addopts
    assert "-l" not in addopts
    assert "--allure-no-capture" in addopts


def test_source_never_starts_tracing() -> None:
    offenders: list[str] = []
    for folder in ("support", "fixtures", "pages", "flows", "clients", "tests", "scripts"):
        for path in (ROOT / folder).rglob("*.py"):
            if path.name == Path(__file__).name:
                continue
            text = path.read_text(encoding="utf-8")
            if "tracing.start" in text or "trace.zip" in text or re.search(r"(?<!py)trace=", text):
                offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


def test_no_trace_sanitizer_script_exists() -> None:
    assert not (ROOT / "scripts" / "sanitize_playwright_trace.py").exists()


def test_purge_removes_trace_zip_har_and_storage_state(tmp_path: Path) -> None:
    for name in ("trace.zip", "a.har", "x.trace", "storage_state.json", "page-trace.json"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    keep = tmp_path / "screenshot.png"
    keep.write_text("x", encoding="utf-8")
    assert len(forbidden_artifact_files(tmp_path)) == 5
    purge_forbidden_artifacts(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["screenshot.png"]


@pytest.mark.parametrize(
    ("url", "public"),
    [
        ("https://shop.test/en/", True),
        ("https://shop.test/cs/cart?action=show", True),
        ("https://shop.test/en/my-account", False),
        ("https://shop.test/cs/order", False),
        ("https://shop.test/en/login?back=my-account", False),
    ],
)
def test_public_url_detection(url: str, public: bool) -> None:
    assert is_public_url(url) is public
