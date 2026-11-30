"""Product detail: variant, quantity, and adding to the cart (4.2)."""

import re

from playwright.sync_api import Locator, Page

from pages.cart_page import CartPage


class ProductDetailPage:
    def __init__(self, page: Page) -> None:
        self._page = page

    @property
    def title(self) -> Locator:
        return self._page.locator("h1")

    @property
    def quantity_input(self) -> Locator:
        return self._page.locator("#quantity_wanted")

    @property
    def add_to_cart_button(self) -> Locator:
        return self._page.locator("button.add-to-cart")

    @property
    def added_to_cart_dialog(self) -> Locator:
        return self._page.locator("#blockcart-modal")

    def variant_option(self, attribute_value_id: int) -> Locator:
        return self._page.locator(
            f'form#add-to-cart-or-refresh select option[value="{attribute_value_id}"]'
        )

    def select_variant(self, attribute_value_id: int) -> None:
        """Choose by attribute-value id; returns after the page has refreshed for the variant."""
        value = str(attribute_value_id)
        select = self._page.locator("form#add-to-cart-or-refresh select").filter(
            has=self._page.locator(f'option[value="{value}"]')
        )
        if select.input_value() == value:
            return
        with self._page.expect_response(lambda response: "action=refresh" in response.url):
            select.select_option(value)

    def set_quantity(self, quantity: int) -> None:
        self.quantity_input.fill(str(quantity))
        self.quantity_input.blur()

    def add_to_cart(self) -> None:
        self.add_to_cart_button.click()
        self.added_to_cart_dialog.wait_for(state="visible")

    def proceed_to_cart(self) -> CartPage:
        self.added_to_cart_dialog.locator("a.btn-primary").click()
        self._page.wait_for_url(re.compile(r"action=show"))
        return CartPage(self._page)
