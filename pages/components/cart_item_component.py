"""One cart line, located by the product and combination ids (4.4)."""

from playwright.sync_api import Locator, Page


class CartItemComponent:
    def __init__(self, page: Page, id_product: int, id_product_attribute: int) -> None:
        self.root: Locator = page.locator("li.cart-item").filter(
            has=page.locator(
                f'a.remove-from-cart[data-id-product="{id_product}"]'
                f'[data-id-product-attribute="{id_product_attribute}"]'
            )
        )

    @property
    def name(self) -> Locator:
        return self.root.locator(".product-line-info a.label")

    @property
    def variant_values(self) -> Locator:
        return self.root.locator(".product-line-info > .value")

    @property
    def quantity_input(self) -> Locator:
        return self.root.locator("input.js-cart-line-product-quantity")

    @property
    def unit_price(self) -> Locator:
        return self.root.locator(".current-price .price")

    @property
    def line_total(self) -> Locator:
        return self.root.locator(".product-line-actions .product-price strong")

    @property
    def remove_link(self) -> Locator:
        return self.root.locator("a.remove-from-cart")
