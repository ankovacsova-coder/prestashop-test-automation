"""Order confirmation with the dedicated account (R-STATE-03 to R-STATE-06, 4.6 increment 4).

Runs only in the `order_confirmation` job of a manual pre_submission dispatch with
`confirm_order=true`: other runs deselect it, and `order_confirmation_enabled` stops it before
navigation otherwise. It creates an order, so it has an area and a priority marker but no suite
marker (4.4, R-STATE exception). It is never retried after confirmation (R-STATE-05) and recording
is off (R-ART-01, sensitive marker).

Leak rules: steps use the alias `dedicated-customer`; the saved address, the confirmation page
text, its URL (order id, secure key), and the order reference are never read into a message,
step, attachment, or log. Account data and the post-confirmation state are checked with locator
methods (count, visibility, input_value) and fail with fixed messages, never with `expect`, whose
failure output would include the received text or URL. No Webservice write and no `orders` call.
"""

import allure
import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

from fixtures.app_fixtures import ProductInStock
from flows.checkout_flow import CheckoutFlow
from pages.checkout_page import CheckoutPage
from pages.home_page import HomePage
from pages.product_detail_page import ProductDetailPage
from support.checkout_scenarios import CheckoutScenario, load_checkout_scenarios
from support.money import money, parse_money, parse_shipping_price

pytestmark = [pytest.mark.order_confirmation, pytest.mark.p1]

SCENARIO = load_checkout_scenarios("registered")["cz-czk-en-reg"]
QUANTITY = 1
ADDRESS_PREREQUISITE = (
    "dedicated account has no selected Czech delivery address - manual prerequisite (R-PRE)"
)
CONFIRMATION_NOT_SHOWN = (
    "Order confirmation page was not shown; the order state is uncertain (R-STATE-05)"
)


def _require_stock_margin(product: ProductInStock) -> None:
    # product_in_stock already failed unless the API quantity is >= min_stock (R-PRE-02).
    if product.min_stock <= QUANTITY:
        pytest.fail(
            "min_stock must leave stock after the order; never order the last item (R-PRE-02)",
            pytrace=False,
        )


def _selected_address_is_single_and_shared(checkout: CheckoutPage) -> bool:
    return (
        checkout.current_step("addresses").count() == 1
        and checkout.selected_delivery_address.count() == 1
        and checkout.invoice_address_radios.count() == 0
    )


def _require_czech_delivery_address(checkout: CheckoutPage, scenario: CheckoutScenario) -> None:
    """Read-only: the edit form is opened to read the country and never filled or submitted."""
    met = False
    try:
        checkout.current_step("addresses").wait_for()
        if _selected_address_is_single_and_shared(checkout):
            checkout.open_selected_address_form()
            is_czech = (
                checkout.country_select.count() == 1
                and checkout.country_select.input_value() == str(scenario.id_country)
            )
            checkout.open(scenario.locale)
            checkout.current_step("addresses").wait_for()
            met = is_czech and _selected_address_is_single_and_shared(checkout)
    except PlaywrightError:
        met = False
    if not met:
        pytest.fail(ADDRESS_PREREQUISITE, pytrace=False)


def _assert_order_review(
    checkout: CheckoutPage, scenario: CheckoutScenario, product: ProductInStock
) -> None:
    assert scenario.selected_carrier is not None
    assert scenario.selected_payment is not None
    on_payment_step = checkout.current_step("payment").count()
    assert on_payment_step == 1, "Order review (payment step) is not the current step"

    products = checkout.summary_products.count()
    names = [text.strip().lower() for text in checkout.summary_product_names.all_text_contents()]
    quantities = [text.strip() for text in checkout.summary_product_quantities.all_text_contents()]
    assert products == 1, "Order review must list exactly one product line"
    assert names == [product.api_name_en.lower()], "Order review lists another product"
    assert quantities == [f"x{QUANTITY}"], "Order review lists another quantity"

    carriers = [text.strip() for text in checkout.carrier_names.all_text_contents()]
    prices = [parse_shipping_price(text) for text in checkout.carrier_prices.all_text_contents()]
    assert carriers == [carrier.name for carrier in scenario.carriers]
    assert prices == [carrier.price for carrier in scenario.carriers]

    modules = [
        checkout.payment_options.nth(index).get_attribute("data-module-name")
        for index in range(checkout.payment_options.count())
    ]
    assert modules == list(scenario.payment_modules)
    assert checkout.payment_option(scenario.selected_payment).is_checked()
    assert checkout.terms_checkbox.count() == 1
    assert checkout.terms_checkbox.is_checked()
    assert checkout.place_order_button.count() == 1
    assert checkout.place_order_button.is_enabled()

    baseline = product.ui_prices[scenario.currency]["discounted"]
    assert baseline is not None, "The checkout product must have a recorded discounted price"
    subtotal = parse_money(checkout.subtotal.inner_text())
    shipping = parse_shipping_price(checkout.shipping.inner_text())
    total = parse_money(checkout.total.inner_text())
    assert subtotal == money(baseline) * QUANTITY
    assert shipping == scenario.carrier_price(scenario.selected_carrier)
    assert total == money(subtotal + shipping)


def test_dedicated_customer_confirms_order_with_offline_payment(
    order_confirmation_enabled: None,
    product_in_stock: ProductInStock,
    logged_in_customer: str,
    page: Page,
) -> None:
    scenario = SCENARIO
    product = product_in_stock
    _require_stock_margin(product)

    with allure.step("Add the approved product to the cart of dedicated-customer"):
        home = HomePage(page)
        home.open(scenario.locale)
        home.header.select_currency(scenario.currency)
        detail = ProductDetailPage(page)
        detail.open(scenario.locale, product.id_product, product.id_product_attribute)
        if product.attribute_value_id is not None:
            detail.select_variant(product.attribute_value_id)
        detail.add_to_cart()
        checkout = detail.proceed_to_cart().proceed_to_checkout()

    with allure.step("Require the saved Czech delivery address (manual prerequisite)"):
        _require_czech_delivery_address(checkout, scenario)

    with allure.step("Saved address, My carrier, offline payment, and terms"):
        CheckoutFlow(checkout).prepare_signed_in_order(scenario)

    with allure.step("Order review shows the product, total, and payment"):
        _assert_order_review(checkout, scenario, product)

    with allure.step("Confirm the order once; the order state is uncertain from here on"):
        confirmed = False
        try:
            checkout.confirm_order()
            checkout.wait_for_confirmation()
            confirmed = (
                checkout.confirmation_block.count() == 1
                and checkout.confirmation_block.is_visible()
            )
        except PlaywrightError:
            confirmed = False
        if not confirmed:
            pytest.fail(CONFIRMATION_NOT_SHOWN, pytrace=False)
