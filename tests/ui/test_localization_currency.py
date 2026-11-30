"""Localisation and currency: price formats and critical texts per locale (4.6 increment 5).

Expected format rules come from locale-expectations.json, prices from products.json (R-PRE-03).
"""

import re

import pytest
from playwright.sync_api import Page, expect

from fixtures.app_fixtures import ProductInStock
from fixtures.locale_fixtures import LocaleSession
from i18n.texts import get_texts
from pages.product_detail_page import ProductDetailPage
from support.locale_formats import load_price_formats
from support.money import money, parse_money

pytestmark = [pytest.mark.localization, pytest.mark.p2, pytest.mark.regression]

FORMATS = load_price_formats()


@pytest.mark.parametrize("currency", ["CZK", "EUR", "USD"])
@pytest.mark.parametrize("locale", ["en", "cs"], indirect=True)
def test_price_is_displayed_in_locale_currency_format(
    locale: LocaleSession, currency: str, page: Page, product_in_stock: ProductInStock
) -> None:
    price_format = FORMATS[(locale.code, currency)]
    prices = product_in_stock.ui_prices[currency]
    assert prices["discounted"] is not None
    assert prices["regular"] is not None
    locale.home.header.select_currency(currency)
    detail = ProductDetailPage(page)

    detail.open(locale.code, product_in_stock.id_product, product_in_stock.id_product_attribute)

    expect(detail.current_price).to_be_visible()
    current = detail.current_price.inner_text()
    regular = detail.regular_price.inner_text()
    assert price_format.matches(current), f"{current!r} does not match {price_format}"
    assert price_format.matches(regular), f"{regular!r} does not match {price_format}"
    assert parse_money(current) == money(prices["discounted"])
    assert parse_money(regular) == money(prices["regular"])


@pytest.mark.parametrize("locale", ["en", "cs"], indirect=True)
def test_critical_texts_match_locale(
    locale: LocaleSession, page: Page, product_in_stock: ProductInStock
) -> None:
    texts = get_texts(locale.code)
    detail = ProductDetailPage(page)

    expect(page.locator("html")).to_have_attribute("lang", texts.html_lang)
    expect(locale.home.header.search_input).to_have_attribute(
        "placeholder", texts.search_placeholder
    )
    detail.open(locale.code, product_in_stock.id_product, product_in_stock.id_product_attribute)
    expect(detail.add_to_cart_button).to_contain_text(
        re.compile(re.escape(texts.add_to_cart_label), re.IGNORECASE)
    )
