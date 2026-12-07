"""Remove the analytics tag that Allure Report 3 embeds into every generated page (R-ART-09).

Allure 3 writes a Google Analytics loader (`googletagmanager.com/gtag/js`) plus an inline
`gtag(...)` configuration block into each report `index.html`; it has no option to turn this
off. The public dashboard must not make visitors' browsers contact a third-party tracker, so
this runs right after `allure generate`. Only the exact known block is removed; if the template
ever changes, the block stays and `check_published_report.py` fails on the leftover reference
(fail closed).

Usage: python -m scripts.strip_report_analytics REPORT_DIR [REPORT_DIR ...]
"""

import argparse
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

ANALYTICS_BLOCK: Final = re.compile(
    r"[ \t]*<script async src=\"https://www\.googletagmanager\.com/gtag/js\?id=[A-Z0-9-]+\">"
    r"</script>\s*<script>\s*"
    r"window\.dataLayer = window\.dataLayer \|\| \[\];\s*"
    r"function gtag\(\)\{dataLayer\.push\(arguments\);\}\s*"
    r"gtag\('js', new Date\(\)\);\s*"
    r"gtag\('config', '[A-Z0-9-]+', \{[^{}<]*\}\);\s*"
    r"</script>[ \t]*\r?\n?"
)


def strip_html(text: str) -> tuple[str, int]:
    return ANALYTICS_BLOCK.subn("", text)


def strip_directory(directory: Path) -> int:
    """Strip the block from every HTML file below `directory`; returns the files changed."""
    changed = 0
    for path in sorted(directory.rglob("*.html")):
        text = path.read_text(encoding="utf-8")
        stripped, count = strip_html(text)
        if count:
            path.write_text(stripped, encoding="utf-8", newline="")
            changed += 1
    return changed


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs="+", type=Path)
    args = parser.parse_args(argv)
    missing = [d for d in args.directories if not d.is_dir()]
    if missing:
        print(f"report directory not found: {', '.join(d.name for d in missing)}", file=sys.stderr)
        return 1
    changed = sum(strip_directory(directory) for directory in args.directories)
    print(f"removed the analytics tag from {changed} report page(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
