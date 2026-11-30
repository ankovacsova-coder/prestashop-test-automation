"""One product card in a product list, located by the product and combination ids (4.4)."""

from playwright.sync_api import Locator, Page


class ProductCardComponent:
    def __init__(self, page: Page, id_product: int, id_product_attribute: int) -> None:
        self.root: Locator = page.locator(
            f'article.product-miniature[data-id-product="{id_product}"]'
            f'[data-id-product-attribute="{id_product_attribute}"]'
        )

    @property
    def title_link(self) -> Locator:
        return self.root.locator(".product-title a")

    @property
    def image(self) -> Locator:
        return self.root.locator(".product-thumbnail img")

    @property
    def price(self) -> Locator:
        return self.root.locator(".product-price-and-shipping .price")
