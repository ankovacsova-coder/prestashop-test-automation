"""Static guard for R-STATE-03: one method clicks PLACE ORDER, one test calls it, no `orders`."""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCANNED = ("pages", "flows", "fixtures", "tests", "support", "clients", "scripts", "config")
THIS_FILE = Path(__file__).resolve()
CHECKOUT_PAGE = ROOT / "pages" / "checkout_page.py"
ORDER_TEST = ROOT / "tests" / "ui" / "test_order_confirmation.py"
WEBSERVICE_CLIENT = ROOT / "clients" / "prestashop_webservice_client.py"
WEBSERVICE_CLIENT_TEST = ROOT / "tests" / "unit" / "test_webservice_client.py"
CLICK_ON_PLACE_ORDER = re.compile(
    r"place_order\w*(\(\))?\s*\.\s*(click|dblclick|press|tap|dispatch_event|check)\s*\(",
    re.IGNORECASE,
)
SELECTOR = "payment-confirmation"
ORDERS_ENDPOINT = re.compile(r"""(/api/orders\b|["']orders["'])""")


def _sources() -> list[Path]:
    return [
        path
        for folder in SCANNED
        for path in (ROOT / folder).rglob("*.py")
        if path.resolve() != THIS_FILE
    ]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _confirm_order_calls(path: Path) -> int:
    return sum(
        1
        for node in ast.walk(ast.parse(_read(path)))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "confirm_order"
    )


def test_confirm_order_is_defined_only_in_the_checkout_page() -> None:
    definers = [
        path.relative_to(ROOT).as_posix()
        for path in _sources()
        if re.search(r"def confirm_order\b", _read(path))
    ]
    assert definers == ["pages/checkout_page.py"]


def test_confirm_order_is_called_once_and_only_by_the_order_test() -> None:
    calls = {path.resolve(): _confirm_order_calls(path) for path in _sources()}
    callers = {path: count for path, count in calls.items() if count}
    assert callers == {ORDER_TEST.resolve(): 1}


def test_checkout_flow_never_confirms() -> None:
    path = ROOT / "flows" / "checkout_flow.py"
    assert _confirm_order_calls(path) == 0
    assert not CLICK_ON_PLACE_ORDER.search(_read(path))


def test_place_order_is_clicked_only_inside_confirm_order() -> None:
    offenders = [
        str(path.relative_to(ROOT))
        for path in _sources()
        if path != CHECKOUT_PAGE and CLICK_ON_PLACE_ORDER.search(_read(path))
    ]
    assert offenders == []
    tree = ast.parse(_read(CHECKOUT_PAGE))
    clicking = [
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef)
        and CLICK_ON_PLACE_ORDER.search(ast.get_source_segment(_read(CHECKOUT_PAGE), node) or "")
    ]
    assert clicking == ["confirm_order"]


def test_place_order_selector_is_only_defined_in_checkout_page() -> None:
    offenders = [
        str(path.relative_to(ROOT))
        for path in _sources()
        if SELECTOR in _read(path) and path != CHECKOUT_PAGE
    ]
    assert offenders == []


def test_no_orders_endpoint_is_called() -> None:
    # The Webservice client lists `orders` only to refuse it (R-API), and its unit tests assert
    # that refusal; nothing else names the endpoint.
    allowed = {WEBSERVICE_CLIENT, WEBSERVICE_CLIENT_TEST}
    offenders = [
        str(path.relative_to(ROOT))
        for path in _sources()
        if path not in allowed and ORDERS_ENDPOINT.search(_read(path))
    ]
    assert offenders == []
    client = _read(WEBSERVICE_CLIENT)
    assert len(ORDERS_ENDPOINT.findall(client)) == 1


def test_guard_patterns_detect_violations() -> None:
    assert CLICK_ON_PLACE_ORDER.search("checkout.place_order_button.click()")
    assert ORDERS_ENDPOINT.search('client.get("orders")')
    assert ORDERS_ENDPOINT.search("https://shop/api/orders?display=full")
    assert not ORDERS_ENDPOINT.search("order_confirmation_enabled")
