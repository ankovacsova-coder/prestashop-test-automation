"""Guard for R-STATE: no order confirmation and no click on PLACE ORDER anywhere in this stage."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCANNED = ("pages", "flows", "fixtures", "tests")
THIS_FILE = Path(__file__).resolve()
CLICK_ON_PLACE_ORDER = re.compile(
    r"place_order\w*(\(\))?\s*\.\s*(click|dblclick|press|tap|dispatch_event|check)\s*\(",
    re.IGNORECASE,
)
SELECTOR = "payment-confirmation"


def _sources() -> list[Path]:
    return [
        path
        for folder in SCANNED
        for path in (ROOT / folder).rglob("*.py")
        if path.resolve() != THIS_FILE
    ]


def test_no_confirm_order_identifier_exists() -> None:
    offenders = [
        str(path.relative_to(ROOT))
        for path in _sources()
        if "confirm_order" in path.read_text(encoding="utf-8").lower()
    ]
    assert offenders == []


def test_place_order_locator_is_never_clicked() -> None:
    offenders = [
        str(path.relative_to(ROOT))
        for path in _sources()
        if CLICK_ON_PLACE_ORDER.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_place_order_selector_is_only_defined_in_checkout_page() -> None:
    offenders = [
        str(path.relative_to(ROOT))
        for path in _sources()
        if SELECTOR in path.read_text(encoding="utf-8") and path.name != "checkout_page.py"
    ]
    assert offenders == []


def test_guard_pattern_detects_a_click() -> None:
    assert CLICK_ON_PLACE_ORDER.search("checkout.place_order_button.click()")
