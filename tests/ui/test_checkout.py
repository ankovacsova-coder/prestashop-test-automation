"""Guest checkout up to order review before confirmation, and its negative scenarios (4.5, 4.6).

No test places an order: PLACE ORDER is only asserted as visible/enabled/disabled (R-STATE-03).
Expected shipping and payment methods are the recorded baseline in checkout-scenarios.json.
"""

import pytest
from playwright.sync_api import expect

from fixtures.app_fixtures import ProductInStock
from fixtures.checkout_fixtures import GuestCheckoutStarter
from flows.checkout_flow import CheckoutFlow
from pages.checkout_page import CheckoutPage, Consent
from support.checkout_scenarios import (
    CheckoutScenario,
    load_address_rules,
    load_checkout_scenarios,
)
from support.money import money, parse_money, parse_shipping_price

pytestmark = [pytest.mark.checkout, pytest.mark.regression]

SCENARIOS = load_checkout_scenarios("guest")
ADDRESS_RULES = load_address_rules()
BASELINE_TRANSLATED = [SCENARIOS["cz-eur-cs"], SCENARIOS["cz-usd-cs"]]
NO_PAYMENT = [SCENARIOS["us-czk-en"], SCENARIOS["fr-czk-en"]]


def _ids(scenario: CheckoutScenario) -> str:
    return scenario.id


def _expected_subtotal(scenario: CheckoutScenario, product: ProductInStock):  # type: ignore[no-untyped-def]
    if scenario.subtotal is not None:
        return scenario.subtotal
    baseline = product.ui_prices[scenario.currency]["discounted"]
    assert baseline is not None, "The checkout product must have a recorded discounted price"
    return money(baseline)


def _expect_offered_carriers(checkout: CheckoutPage, scenario: CheckoutScenario) -> None:
    expect(checkout.carrier_names).to_have_text([carrier.name for carrier in scenario.carriers])
    prices = [parse_shipping_price(text) for text in checkout.carrier_prices.all_text_contents()]
    assert prices == [carrier.price for carrier in scenario.carriers]


def _expect_review_state(
    checkout: CheckoutPage, scenario: CheckoutScenario, product: ProductInStock
) -> None:
    assert scenario.selected_carrier is not None
    assert scenario.selected_payment is not None
    _expect_offered_carriers(checkout, scenario)
    expect(checkout.current_step("payment")).to_be_visible()
    expect(checkout.payment_options).to_have_count(len(scenario.payment_modules))
    for module in scenario.payment_modules:
        expect(checkout.payment_option(module)).to_have_count(1)
    expect(checkout.payment_option(scenario.selected_payment)).to_be_checked()
    expect(checkout.terms_checkbox).to_be_checked()
    expect(checkout.place_order_button).to_be_enabled()

    subtotal = parse_money(checkout.subtotal.inner_text())
    shipping = parse_shipping_price(checkout.shipping.inner_text())
    total = parse_money(checkout.total.inner_text())
    assert subtotal == _expected_subtotal(scenario, product)
    assert shipping == scenario.carrier_price(scenario.selected_carrier)
    assert total == money(subtotal + shipping)


@pytest.mark.p1
def test_guest_customer_can_review_checkout_with_offline_payment(
    guest_checkout: GuestCheckoutStarter, product_in_stock: ProductInStock
) -> None:
    scenario = SCENARIOS["cz-czk-en"]
    started = guest_checkout.start(scenario.locale, scenario.currency, scenario.iso_code)

    CheckoutFlow(started.checkout).prepare_order(started.customer, scenario)

    _expect_review_state(started.checkout, scenario, product_in_stock)


@pytest.mark.p2
@pytest.mark.parametrize("scenario", BASELINE_TRANSLATED, ids=_ids)
def test_offered_shipping_and_payment_methods_match_baseline(
    scenario: CheckoutScenario,
    guest_checkout: GuestCheckoutStarter,
    product_in_stock: ProductInStock,
) -> None:
    started = guest_checkout.start(scenario.locale, scenario.currency, scenario.iso_code)

    CheckoutFlow(started.checkout).prepare_order(started.customer, scenario)

    _expect_review_state(started.checkout, scenario, product_in_stock)


# Negative scenarios: the CheckoutPage step methods are called directly and stop where the
# observed behaviour stops; the flow is used on positive paths only.


@pytest.mark.p2
@pytest.mark.parametrize(
    "missing",
    [("customer_privacy",), ("psgdpr",), ("customer_privacy", "psgdpr")],
    ids=lambda missing: "+".join(missing),
)
def test_guest_form_is_not_submitted_without_mandatory_consents(
    missing: tuple[Consent, ...], guest_checkout: GuestCheckoutStarter
) -> None:
    started = guest_checkout.start("en", "CZK")
    checkout = started.checkout
    accepted: tuple[Consent, ...] = tuple(
        name for name in ("customer_privacy", "psgdpr") if name not in missing
    )

    checkout.fill_personal_information(started.customer)
    checkout.accept_consents(*accepted)
    checkout.submit_personal_information()

    for name in missing:
        expect(checkout.invalid_consent(name)).to_have_count(1)
    for name in accepted:
        expect(checkout.invalid_consent(name)).to_have_count(0)
    expect(checkout.current_step("personal-information")).to_be_visible()
    expect(checkout.unreachable_step("addresses")).to_be_visible()


@pytest.mark.p2
def test_address_form_flags_missing_required_fields(guest_checkout: GuestCheckoutStarter) -> None:
    started = guest_checkout.start("en", "CZK")
    checkout = started.checkout
    checkout.continue_to_addresses(started.customer)
    checkout.select_country(ADDRESS_RULES["CZ"].id_country)

    checkout.submit_address()

    expect(checkout.invalid_address_fields).to_have_count(3)
    expect(checkout.current_step("addresses")).to_be_visible()
    expect(checkout.unreachable_step("delivery")).to_be_visible()


@pytest.mark.p2
@pytest.mark.parametrize(
    "postcode",
    ADDRESS_RULES["CZ"].rejected_postcode_examples,
    ids=[f"example-{i}" for i in range(1, len(ADDRESS_RULES["CZ"].rejected_postcode_examples) + 1)],
)
def test_address_with_postcode_in_wrong_format_for_country_is_rejected(
    postcode: str, guest_checkout: GuestCheckoutStarter
) -> None:
    rule = ADDRESS_RULES["CZ"]
    started = guest_checkout.start("en", "CZK", rule.iso_code)
    checkout = started.checkout
    checkout.continue_to_addresses(started.customer)
    checkout.select_country(rule.id_country)
    checkout.fill_address(started.customer, postcode=postcode)

    checkout.submit_address()

    expect(checkout.address_errors).to_have_count(1)
    expect(checkout.current_step("addresses")).to_be_visible()
    expect(checkout.unreachable_step("delivery")).to_be_visible()


@pytest.mark.p2
def test_state_is_required_only_for_countries_with_states(
    guest_checkout: GuestCheckoutStarter,
) -> None:
    us, cz = ADDRESS_RULES["US"], ADDRESS_RULES["CZ"]
    started = guest_checkout.start("en", "CZK", us.iso_code)
    checkout = started.checkout
    checkout.continue_to_addresses(started.customer)
    checkout.select_country(us.id_country)
    checkout.fill_address(started.customer)

    checkout.submit_address()

    assert us.has_state_selector
    expect(checkout.state_select).to_be_visible()
    expect(checkout.invalid_address_fields).to_have_count(1)
    expect(checkout.state_select).to_have_value("")
    expect(checkout.current_step("addresses")).to_be_visible()

    checkout.select_country(cz.id_country)

    assert not cz.has_state_selector
    expect(checkout.state_select).to_have_count(0)


@pytest.mark.p2
@pytest.mark.parametrize("scenario", NO_PAYMENT, ids=_ids)
def test_no_payment_method_is_offered_for_delivery_country_without_payment(
    scenario: CheckoutScenario,
    guest_checkout: GuestCheckoutStarter,
    product_in_stock: ProductInStock,
) -> None:
    assert scenario.selected_carrier is not None
    started = guest_checkout.start(scenario.locale, scenario.currency, scenario.iso_code)
    checkout = started.checkout
    checkout.continue_to_addresses(started.customer)
    checkout.continue_to_delivery(started.customer, scenario.id_country, scenario.state)
    _expect_offered_carriers(checkout, scenario)
    checkout.select_carrier(scenario.selected_carrier)

    checkout.continue_to_payment()

    expect(checkout.no_payment_method_notice).to_be_visible()
    expect(checkout.payment_options).to_have_count(0)
    expect(checkout.place_order_button).to_be_disabled()
    subtotal = parse_money(checkout.subtotal.inner_text())
    shipping = parse_shipping_price(checkout.shipping.inner_text())
    assert subtotal == _expected_subtotal(scenario, product_in_stock)
    assert shipping == scenario.carrier_price(scenario.selected_carrier)
    assert parse_money(checkout.total.inner_text()) == money(subtotal + shipping)


@pytest.mark.p2
def test_checkout_cannot_continue_to_payment_without_carrier_for_delivery_country(
    guest_checkout: GuestCheckoutStarter,
) -> None:
    scenario = SCENARIOS["gb-czk-en"]
    started = guest_checkout.start(scenario.locale, scenario.currency, scenario.iso_code)
    checkout = started.checkout
    checkout.continue_to_addresses(started.customer)

    checkout.continue_to_delivery(started.customer, scenario.id_country)

    expect(checkout.carrier_options).to_have_count(0)
    expect(checkout.current_step("delivery")).to_be_visible()
    expect(checkout.unreachable_step("payment")).to_be_visible()
    expect(checkout.place_order_button).to_have_count(0)


@pytest.mark.p2
def test_place_order_stays_disabled_until_terms_are_accepted(
    guest_checkout: GuestCheckoutStarter,
) -> None:
    scenario = SCENARIOS["cz-czk-en"]
    assert scenario.selected_payment is not None
    started = guest_checkout.start(scenario.locale, scenario.currency, scenario.iso_code)
    checkout = started.checkout
    checkout.continue_to_addresses(started.customer)
    checkout.continue_to_delivery(started.customer, scenario.id_country)
    checkout.continue_to_payment()

    checkout.select_payment(scenario.selected_payment)

    expect(checkout.terms_checkbox).not_to_be_checked()
    expect(checkout.place_order_button).to_be_disabled()
    checkout.accept_terms()
    expect(checkout.place_order_button).to_be_enabled()
