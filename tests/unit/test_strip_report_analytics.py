"""Removal of the analytics tag Allure 3 embeds into generated pages (R-ART-09)."""

from pathlib import Path

from scripts.check_published_report import ANALYTICS
from scripts.strip_report_analytics import main, strip_directory, strip_html

# Verbatim shape of the block in @allurereport/plugin-awesome 3.33.0 (generators.js).
ALLURE_BLOCK = """    <script async src="https://www.googletagmanager.com/gtag/js?id=G-LNDJ3J7WT0"></script>
    <script>
        window.dataLayer = window.dataLayer || [];
        function gtag(){dataLayer.push(arguments);}
        gtag('js', new Date());
        gtag('config', 'G-LNDJ3J7WT0', {
          "report": "awesome",
          "allureVersion": "3.33.0",
          "reportUuid": "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
          "single_file": "false"
        });
    </script>
"""
BEFORE = '<body>\n    <script   src="app-1.js"></script>\n'
AFTER = "    <script>window.allureReportData = [];</script>\n</body>\n"
PAGE = BEFORE + ALLURE_BLOCK + AFTER


def test_known_block_is_removed_and_the_rest_kept() -> None:
    stripped, count = strip_html(PAGE)

    assert count == 1
    assert stripped == BEFORE + AFTER
    assert not ANALYTICS.search(stripped.encode())


def test_changed_template_is_left_for_the_check_to_fail() -> None:
    changed = PAGE.replace("gtag('js', new Date());", "gtag('js', Date.now());")

    stripped, count = strip_html(changed)

    assert count == 0
    assert ANALYTICS.search(stripped.encode())


def test_page_without_analytics_is_unchanged() -> None:
    assert strip_html(BEFORE + AFTER) == (BEFORE + AFTER, 0)


def test_directory_strip_covers_nested_pages(tmp_path: Path) -> None:
    (tmp_path / "awesome").mkdir()
    (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")
    (tmp_path / "awesome" / "index.html").write_text(PAGE, encoding="utf-8")
    (tmp_path / "app-1.js").write_text("gtag(", encoding="utf-8")

    assert strip_directory(tmp_path) == 2
    assert (tmp_path / "awesome" / "index.html").read_text(encoding="utf-8") == BEFORE + AFTER
    assert (tmp_path / "app-1.js").read_text(encoding="utf-8") == "gtag("


def test_cli_fails_for_missing_directory(tmp_path: Path) -> None:
    assert main([str(tmp_path / "missing")]) == 1
    assert main([str(tmp_path)]) == 0
