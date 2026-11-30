"""Search results: product cards and opening a product (4.2)."""

import re

from playwright.sync_api import Locator, Page

from pages.components.product_card_component import ProductCardComponent
from pages.product_detail_page import ProductDetailPage


class SearchResultsPage:
    def __init__(self, page: Page) -> None:
        self._page = page

    @property
    def cards(self) -> Locator:
        return self._page.locator("article.product-miniature")

    def product_card(self, id_product: int, id_product_attribute: int) -> ProductCardComponent:
        return ProductCardComponent(self._page, id_product, id_product_attribute)

    def open_product(self, card: ProductCardComponent) -> ProductDetailPage:
        card.title_link.click()
        self._page.wait_for_url(re.compile(r"/\d+-\d+-"))
        return ProductDetailPage(self._page)
