"""Catalog search and image loading on the English store (4.6 increment 5)."""

import pytest
from playwright.sync_api import Page, expect

from fixtures.app_fixtures import ProductInStock
from pages.home_page import HomePage

pytestmark = [pytest.mark.catalog, pytest.mark.p2, pytest.mark.regression]


def test_search_result_and_product_images_are_loaded(
    page: Page, product_in_stock: ProductInStock
) -> None:
    home = HomePage(page)
    home.open("en")

    results = home.search(product_in_stock.search_term)
    card = results.product_card(product_in_stock.id_product, product_in_stock.id_product_attribute)
    expect(card.root).to_be_visible()
    expect(card.image).to_be_visible()
    expect(card.image).not_to_have_js_property("naturalWidth", 0)

    detail = results.open_product(card)

    expect(detail.cover_image).to_be_visible()
    expect(detail.cover_image).not_to_have_js_property("naturalWidth", 0)
