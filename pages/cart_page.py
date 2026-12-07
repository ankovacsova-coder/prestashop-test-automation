"""Cart page: lines, products subtotal, and removal of a line (4.2)."""

from playwright.sync_api import Locator, Page

from pages.checkout_page import CheckoutPage
from pages.components.cart_item_component import CartItemComponent
from pages.locale import Locale


class CartPage:
    def __init__(self, page: Page) -> None:
        self._page = page

    def open(self, locale: Locale) -> None:
        self._page.goto(f"/{locale}/cart?action=show")

    @property
    def items(self) -> Locator:
        return self._page.locator("li.cart-item")

    @property
    def line_totals(self) -> Locator:
        return self._page.locator("li.cart-item .product-line-actions .product-price strong")

    @property
    def products_subtotal(self) -> Locator:
        return self._page.locator("#cart-subtotal-products .value")

    @property
    def checkout_button(self) -> Locator:
        return self._page.locator(".cart-detailed-actions a.btn-primary")

    def proceed_to_checkout(self) -> CheckoutPage:
        self.checkout_button.click()
        checkout = CheckoutPage(self._page)
        checkout.wait_for_checkout()
        return checkout

    def item(self, id_product: int, id_product_attribute: int) -> CartItemComponent:
        return CartItemComponent(self._page, id_product, id_product_attribute)

    def remove(self, item: CartItemComponent) -> None:
        item.remove_link.click()
        item.root.wait_for(state="detached")

    def remove_all(self) -> None:
        """Remove every line, one at a time; each removal re-renders the cart."""
        while (count := self.items.count()) > 0:
            self.items.first.locator("a.remove-from-cart").click()
            self.items.nth(count - 1).wait_for(state="detached")
