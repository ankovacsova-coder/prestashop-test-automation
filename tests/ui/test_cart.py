"""Cart: the smoke journey of increment 3 (4.6) on the English store in CZK."""

import re

import pytest
from playwright.sync_api import Page, expect

from fixtures.app_fixtures import ProductInStock
from fixtures.cart_fixtures import CartTracker
from pages.home_page import HomePage
from support.money import money, parse_money, sum_money

pytestmark = [pytest.mark.cart, pytest.mark.p1, pytest.mark.smoke]

CURRENCY = "CZK"
QUANTITY = 2


def test_customer_can_add_selected_variant_in_quantity_two_to_cart(
    page: Page,
    product_in_stock: ProductInStock,
    clean_cart: CartTracker,
) -> None:
    product = product_in_stock
    assert product.attribute_value_id is not None
    baseline_price = product.ui_prices[CURRENCY]["discounted"]
    assert baseline_price is not None, "The smoke product must have a recorded discounted price"
    clean_cart.track(product.id_product, product.id_product_attribute)
    home = HomePage(page)
    home.open("en")
    home.header.select_currency(CURRENCY)
    expect(home.header.selected_currency).to_contain_text(CURRENCY)

    results = home.search(product.search_term)
    card = results.product_card(product.id_product, product.id_product_attribute)
    expect(card.root).to_be_visible()
    detail = results.open_product(card)
    expect(page).to_have_url(re.compile(rf"/{product.id_product}-{product.id_product_attribute}-"))
    variant_label = detail.variant_option(product.attribute_value_id).get_attribute("title")
    detail.select_variant(product.attribute_value_id)
    detail.set_quantity(QUANTITY)
    detail.add_to_cart()
    cart = detail.proceed_to_cart()

    item = cart.item(product.id_product, product.id_product_attribute)
    expect(cart.items).to_have_count(1)
    expect(item.remove_link).to_have_attribute(
        "data-id-product-attribute", str(product.id_product_attribute)
    )
    expect(item.name).to_have_text(re.compile(f"^{re.escape(product.api_name_en)}$", re.IGNORECASE))
    expect(item.variant_values).to_have_text(variant_label or "")
    expect(item.quantity_input).to_have_value(str(QUANTITY))
    expect(item.unit_price).to_be_visible()
    unit_price = parse_money(item.unit_price.inner_text())
    line_total = parse_money(item.line_total.inner_text())
    subtotal = parse_money(cart.products_subtotal.inner_text())
    line_totals = [parse_money(text) for text in cart.line_totals.all_inner_texts()]
    assert unit_price == money(baseline_price)
    assert line_total == money(unit_price * QUANTITY)
    assert subtotal == sum_money(line_totals)
