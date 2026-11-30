"""Cart fixtures (4.2). A fresh guest browser context starts with an empty cart (R-PAR-01);
after the test only the lines the test itself registered are removed through the UI."""

from collections.abc import Iterator

import pytest
from playwright.sync_api import Page

from pages.cart_page import CartPage


class CartTracker:
    def __init__(self) -> None:
        self.lines: list[tuple[int, int]] = []

    def track(self, id_product: int, id_product_attribute: int) -> None:
        self.lines.append((id_product, id_product_attribute))


@pytest.fixture
def clean_cart(page: Page) -> Iterator[CartTracker]:
    tracker = CartTracker()
    yield tracker
    if not tracker.lines:
        return
    cart = CartPage(page)
    cart.open("en")
    for id_product, id_product_attribute in tracker.lines:
        item = cart.item(id_product, id_product_attribute)
        if item.root.count():
            cart.remove(item)
