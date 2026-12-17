"""Second protection layer before publication (6.1, R-REP-02, R-ART-09)."""

import io
import json
import tarfile
from pathlib import Path

import pytest

from config.settings import (
    CONFIRMATION_URL_FRAGMENTS,
    GENERATED_IDENTIFIER_PREFIXES,
    PROJECT_ROOT,
)
from scripts.build_dashboard_metrics import FAILURE_EVENTS_FILE, upsert_failure_events
from scripts.check_published_report import (
    CheckError,
    check_site,
    main,
    pinned_allure_version,
    vendor_hashes,
)

SECRET = "ReadApiKey0123456789"
ENV = {"PRESTASHOP_READ_API_KEY": SECRET}
VENDOR_JS = b"function t(e){return e.token||e.authorization}"
VENDOR_LICENSE = b"MIT License: see the cookie policy."
VERSION = "3.33.0"


def _node_modules(root: Path, version: str = VERSION) -> Path:
    node_modules = root / "node_modules"
    (node_modules / "allure").mkdir(parents=True)
    (node_modules / "allure" / "package.json").write_text(json.dumps({"version": version}))
    static = node_modules / "@allurereport" / "plugin-awesome" / "dist" / "static"
    static.mkdir(parents=True)
    with tarfile.open(static / "report.tar", "w") as archive:
        for name, data in (("app-1.js", VENDOR_JS), ("app-1.js.LICENSE.txt", VENDOR_LICENSE)):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return node_modules


def _site(root: Path) -> Path:
    site = root / "site"
    report = site / "reports" / "nightly"
    report.mkdir(parents=True)
    (report / "index.html").write_text("<html><body><div id='app'></div></body></html>")
    (report / "app-1.js").write_bytes(VENDOR_JS)
    (report / "app-1.js.LICENSE.txt").write_bytes(VENDOR_LICENSE)
    (report / "data").mkdir()
    (report / "data" / "result.json").write_text(json.dumps({"name": "test_cart_add"}))
    history = site / "dashboard-history" / "nightly"
    history.mkdir(parents=True)
    (history / "history.jsonl").write_text('{"uuid": "a", "timestamp": 1}\n')
    (site / "index.html").write_text("<html>dashboard</html>")
    (site / "metrics.html").write_text("<html>metrics</html>")
    (site / "dashboard-metrics.json").write_text("{}")
    (site / ".nojekyll").write_text("")
    return site


@pytest.fixture
def vendor(tmp_path: Path) -> frozenset[str]:
    return vendor_hashes(_node_modules(tmp_path), VERSION)


def test_clean_site_passes(tmp_path: Path, vendor: frozenset[str]) -> None:
    assert check_site(_site(tmp_path), vendor, ENV) == {}


def test_unmodified_vendor_asset_is_exempt_from_keywords(
    tmp_path: Path, vendor: frozenset[str]
) -> None:
    site = _site(tmp_path)
    assert b"token" in (site / "reports" / "nightly" / "app-1.js").read_bytes()
    assert check_site(site, vendor, ENV) == {}


def test_modified_vendor_asset_copy_is_scanned(tmp_path: Path, vendor: frozenset[str]) -> None:
    site = _site(tmp_path)
    (site / "reports" / "nightly" / "app-1.js").write_bytes(VENDOR_JS + b"//x")

    problems = check_site(site, vendor, ENV)

    assert problems == {"reports/nightly/app-1.js": ["sensitive_keyword"]}


def test_data_file_identical_to_a_vendor_file_is_not_exempt(
    tmp_path: Path, vendor: frozenset[str]
) -> None:
    site = _site(tmp_path)
    (site / "reports" / "nightly" / "data" / "copy.json").write_bytes(VENDOR_JS)

    assert "sensitive_keyword" in check_site(site, vendor, ENV)["reports/nightly/data/copy.json"]


def test_planted_secret_in_data_file_fails(tmp_path: Path, vendor: frozenset[str]) -> None:
    site = _site(tmp_path)
    (site / "reports" / "nightly" / "data" / "result.json").write_text(
        json.dumps({"name": f"test {SECRET}"})
    )

    problems = check_site(site, vendor, ENV)

    assert "secret_value" in problems["reports/nightly/data/result.json"]


def test_secret_in_history_fails(tmp_path: Path, vendor: frozenset[str]) -> None:
    site = _site(tmp_path)
    (site / "dashboard-history" / "nightly" / "pipeline-runs.jsonl").write_text(
        json.dumps({"note": SECRET}) + "\n"
    )

    problems = check_site(site, vendor, ENV)

    assert "secret_value" in problems["dashboard-history/nightly/pipeline-runs.jsonl"]


def test_failure_events_written_by_the_metrics_build_pass(
    tmp_path: Path, vendor: frozenset[str]
) -> None:
    site = _site(tmp_path)
    event = {
        "run_id": "46685172737",
        "run_attempt": 1,
        "job": "nightly-ui",
        "junit_id": "tests.ui.test_checkout::test_guest_customer_can_review_checkout[chromium]",
        "suite": "nightly",
        "t0": "2026-07-01T10:07:30Z",
        "status": "failed",
        "priority": "p1",
    }
    upsert_failure_events(site / "dashboard-history" / "nightly" / FAILURE_EVENTS_FILE, [event])

    assert check_site(site, vendor, ENV) == {}


@pytest.mark.parametrize(
    "text",
    [
        "Authorization: Basic abc",
        "Bearer abcdefghijk",
        "password",
        "Set-Cookie: a=b",
        "session cookie",
        "csrf token",
        "storage_state.json",
    ],
)
def test_keywords_in_data_files_fail(tmp_path: Path, vendor: frozenset[str], text: str) -> None:
    site = _site(tmp_path)
    (site / "metrics.html").write_text(f"<html>{text}</html>")

    assert "sensitive_keyword" in check_site(site, vendor, ENV)["metrics.html"]


@pytest.mark.parametrize(
    "relative",
    [
        "reports/scheduled_registration/data/result.json",
        "dashboard-history/nightly/history.jsonl",
        "metrics.html",
    ],
)
def test_generated_identifiers_fail_anywhere_in_the_site(
    tmp_path: Path, vendor: frozenset[str], relative: str
) -> None:
    # Prefixes are looped, not parametrized, so they never appear in this run's own results.
    for index, prefix in enumerate(GENERATED_IDENTIFIER_PREFIXES):
        site = _site(tmp_path / str(index))
        target = site / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"name": f"{prefix}2026-12-07-1"}))

        assert "generated_identifier" in check_site(site, vendor, ENV)[relative]


@pytest.mark.parametrize(
    "relative",
    [
        "reports/pre_submission/data/result.json",
        "dashboard-history/pre_submission/pipeline-runs.jsonl",
        "metrics.html",
    ],
)
def test_confirmation_url_fragments_fail_anywhere_in_the_site(
    tmp_path: Path, vendor: frozenset[str], relative: str
) -> None:
    # Fragments are looped, not parametrized, so they never appear in this run's own results.
    for index, fragment in enumerate(CONFIRMATION_URL_FRAGMENTS):
        site = _site(tmp_path / str(index))
        target = site / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"url": f"https://shop/en/{fragment}1"}))

        assert "confirmation_url" in check_site(site, vendor, ENV)[relative]


def test_confirmation_url_fragment_in_a_vendor_asset_fails(tmp_path: Path) -> None:
    js = f"var a='{CONFIRMATION_URL_FRAGMENTS[0]}';".encode()
    node_modules = _node_modules(tmp_path)
    with tarfile.open(
        node_modules / "@allurereport" / "plugin-awesome" / "dist" / "static" / "report.tar", "a"
    ) as archive:
        info = tarfile.TarInfo("app-2.js")
        info.size = len(js)
        archive.addfile(info, io.BytesIO(js))
    site = _site(tmp_path)
    (site / "reports" / "nightly" / "app-2.js").write_bytes(js)

    problems = check_site(site, vendor_hashes(node_modules, VERSION), ENV)

    assert problems == {"reports/nightly/app-2.js": ["confirmation_url"]}


def test_generated_identifier_in_a_vendor_asset_fails(tmp_path: Path) -> None:
    js = f"var a='{GENERATED_IDENTIFIER_PREFIXES[0]}';".encode()
    node_modules = _node_modules(tmp_path)
    with tarfile.open(
        node_modules / "@allurereport" / "plugin-awesome" / "dist" / "static" / "report.tar", "a"
    ) as archive:
        info = tarfile.TarInfo("app-2.js")
        info.size = len(js)
        archive.addfile(info, io.BytesIO(js))
    site = _site(tmp_path)
    (site / "reports" / "nightly" / "app-2.js").write_bytes(js)

    problems = check_site(site, vendor_hashes(node_modules, VERSION), ENV)

    assert problems == {"reports/nightly/app-2.js": ["generated_identifier"]}


@pytest.mark.parametrize(
    "text",
    [
        '<script async src="https://www.googletagmanager.com/gtag/js?id=G-X"></script>',
        "<script>gtag('js', new Date());</script>",
    ],
)
def test_analytics_reference_fails_even_in_vendor_files(tmp_path: Path, text: str) -> None:
    node_modules = _node_modules(tmp_path)
    site = _site(tmp_path)
    (site / "reports" / "nightly" / "index.html").write_text(f"<html>{text}</html>")

    problems = check_site(site, vendor_hashes(node_modules, VERSION), ENV)

    assert "analytics_tag" in problems["reports/nightly/index.html"]


@pytest.mark.parametrize(
    ("relative", "kind"),
    [
        ("raw-allure-results/x.json", "not_allowlisted"),
        ("junit.xml", "not_allowlisted"),
        ("reports/diagnostic/index.html", "not_a_dashboard_suite"),
        ("dashboard-history/diagnostic/history.jsonl", "not_a_dashboard_suite"),
        ("dashboard-history/nightly/notes.txt", "not_allowlisted"),
        ("reports/nightly/network.har", "forbidden_artifact"),
        ("reports/nightly/data/attachments/a.txt", "attachments"),
    ],
)
def test_structure_violations_fail(
    tmp_path: Path, vendor: frozenset[str], relative: str, kind: str
) -> None:
    site = _site(tmp_path)
    path = site / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x")

    problems = check_site(site, vendor, ENV)

    assert any(kind in kinds for kinds in problems.values())


def test_unexpected_binary_fails(tmp_path: Path, vendor: frozenset[str]) -> None:
    site = _site(tmp_path)
    (site / "reports" / "nightly" / "shot.png").write_bytes(b"\x89PNG\x00\x00data")

    assert check_site(site, vendor, ENV)["reports/nightly/shot.png"] == ["unexpected_binary"]


def test_output_never_contains_the_value(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _node_modules(tmp_path)
    site = _site(tmp_path)
    (site / "metrics.html").write_text(f"<html>{SECRET}</html>")
    monkeypatch.setenv("PRESTASHOP_READ_API_KEY", SECRET)

    code = main(
        [
            str(site),
            "--node-modules",
            str(tmp_path / "node_modules"),
            "--package-json",
            str(_package_json(tmp_path)),
        ]
    )

    captured = capsys.readouterr()
    assert code == 1
    assert "metrics.html: secret_value" in captured.err
    assert SECRET not in captured.err + captured.out


def _package_json(root: Path, version: str = VERSION) -> Path:
    path = root / "package.json"
    path.write_text(json.dumps({"devDependencies": {"allure": version}}))
    return path


def test_installed_version_must_match_the_pin(tmp_path: Path) -> None:
    node_modules = _node_modules(tmp_path, version="3.32.0")
    with pytest.raises(CheckError, match="differs"):
        vendor_hashes(node_modules, VERSION)


def test_missing_node_modules_fails(tmp_path: Path) -> None:
    with pytest.raises(CheckError, match="npm ci"):
        vendor_hashes(tmp_path / "node_modules", VERSION)


@pytest.mark.parametrize("version", ["^3.33.0", "~3.33.0", "latest", "3.33"])
def test_pin_must_be_exact(tmp_path: Path, version: str) -> None:
    with pytest.raises(CheckError, match="exact"):
        pinned_allure_version(_package_json(tmp_path, version))


def test_repository_package_json_is_exactly_pinned() -> None:
    assert pinned_allure_version(PROJECT_ROOT / "package.json") == VERSION
