"""Checkout: personal information, address, shipping, payment, and order review (4.2).

Locators and actions only. PLACE ORDER is exposed as a Locator for visibility/disabled
assertions and is never clicked anywhere in this project before order confirmation is
approved (R-STATE-03); there is deliberately no method that confirms an order.
Carriers have no selectors of their own: their ids differ between runs (Appendix A), so they
are read as text and compared with the baseline.
"""

from typing import Literal

from playwright.sync_api import Locator, Page, Response

from factories.address_factory import GuestCustomer
from pages.locale import Locale

CheckoutStep = Literal["personal-information", "addresses", "delivery", "payment"]
Consent = Literal["customer_privacy", "psgdpr"]


def _is_checkout_refresh(response: Response) -> bool:
    request = response.request
    return request.method == "POST" and request.resource_type in ("xhr", "fetch")


class CheckoutPage:
    def __init__(self, page: Page) -> None:
        self._page = page

    def open(self, locale: Locale) -> None:
        self._page.goto(f"/{locale}/order")

    def step(self, name: CheckoutStep) -> Locator:
        return self._page.locator(f"#checkout-{name}-step")

    def current_step(self, name: CheckoutStep) -> Locator:
        return self._page.locator(f"#checkout-{name}-step.-current")

    def unreachable_step(self, name: CheckoutStep) -> Locator:
        return self._page.locator(f"#checkout-{name}-step.-unreachable")

    # Step 1: personal information (guest form)
    def consent_checkbox(self, name: Consent) -> Locator:
        return self._page.locator(f'#customer-form input[name="{name}"]')

    def invalid_consent(self, name: Consent) -> Locator:
        return self._page.locator(f'#customer-form input[name="{name}"]:invalid')

    def fill_personal_information(self, customer: GuestCustomer) -> None:
        self._page.locator('#customer-form input[name="firstname"]').fill(customer.first_name)
        self._page.locator('#customer-form input[name="lastname"]').fill(customer.last_name)
        self._page.locator('#customer-form input[name="email"]').fill(customer.email)

    def accept_consents(self, *names: Consent) -> None:
        for name in names:
            self.consent_checkbox(name).check()

    def submit_personal_information(self) -> None:
        self._page.locator(
            '#customer-form button[data-link-action="register-new-customer"]'
        ).click()

    # Step 2: address
    @property
    def state_select(self) -> Locator:
        return self._page.locator('#checkout-addresses-step select[name="id_state"]')

    @property
    def invalid_address_fields(self) -> Locator:
        return self._page.locator(
            "#checkout-addresses-step input:invalid, #checkout-addresses-step select:invalid"
        )

    @property
    def address_errors(self) -> Locator:
        return self._page.locator("#checkout-addresses-step .form-group.has-error")

    def select_country(self, id_country: int) -> None:
        """Choosing a country re-renders the address form (state, postcode), so wait for it."""
        select = self._page.locator('#checkout-addresses-step select[name="id_country"]')
        if select.input_value() == str(id_country):
            return
        with self._page.expect_response(_is_checkout_refresh):
            select.select_option(str(id_country))

    def select_state(self, label: str) -> None:
        self.state_select.select_option(label=label)

    def fill_address(self, customer: GuestCustomer, postcode: str | None = None) -> None:
        self._page.locator('#checkout-addresses-step input[name="address1"]').fill(customer.address)
        self._page.locator('#checkout-addresses-step input[name="postcode"]').fill(
            customer.postcode if postcode is None else postcode
        )
        self._page.locator('#checkout-addresses-step input[name="city"]').fill(customer.city)

    def submit_address(self) -> None:
        self._page.locator('#checkout-addresses-step button[name="confirm-addresses"]').click()

    # Step 3: shipping
    @property
    def carrier_options(self) -> Locator:
        return self._page.locator("#js-delivery .delivery-option")

    @property
    def carrier_names(self) -> Locator:
        return self._page.locator("#js-delivery .delivery-option .carrier-name")

    @property
    def carrier_prices(self) -> Locator:
        return self._page.locator("#js-delivery .delivery-option .carrier-price")

    def select_carrier(self, name: str) -> None:
        radio = self.carrier_options.filter(has_text=name).locator('input[type="radio"]')
        if radio.is_checked():
            return
        with self._page.expect_response(_is_checkout_refresh):
            radio.check()

    def submit_delivery(self) -> None:
        self._page.locator('#checkout-delivery-step button[name="confirmDeliveryOption"]').click()

    # Step 4: payment and order review
    @property
    def payment_options(self) -> Locator:
        return self._page.locator('#checkout-payment-step input[name="payment-option"]')

    def payment_option(self, module_name: str) -> Locator:
        return self._page.locator(
            f'#checkout-payment-step input[name="payment-option"][data-module-name="{module_name}"]'
        )

    @property
    def no_payment_method_notice(self) -> Locator:
        return self._page.locator("#checkout-payment-step .alert.alert-danger")

    @property
    def terms_checkbox(self) -> Locator:
        return self._page.locator('#conditions-to-approve input[type="checkbox"]')

    @property
    def place_order_button(self) -> Locator:
        """Locator only: asserted for visibility/disabled state, never clicked (R-STATE-03)."""
        return self._page.locator("#payment-confirmation button")

    def select_payment(self, module_name: str) -> None:
        self.payment_option(module_name).check()

    def accept_terms(self) -> None:
        self.terms_checkbox.check()

    # Order summary
    @property
    def subtotal(self) -> Locator:
        return self._page.locator("#cart-subtotal-products .value")

    @property
    def shipping(self) -> Locator:
        return self._page.locator("#cart-subtotal-shipping .value")

    @property
    def total(self) -> Locator:
        return self._page.locator(".cart-summary-line.cart-total .value")

    # Step transitions that wait for the next step to become current
    def _wait_for_step(self, name: CheckoutStep) -> None:
        """Wait for the step and for the reloaded page's scripts.

        A submit reloads the page. The step element is in the DOM while the synchronous scripts at
        the end of the body have not run yet, so the handlers that send the shipping and country
        XHRs may not be bound. The load state of the new document guarantees that they are.
        """
        self.current_step(name).wait_for()
        self._page.wait_for_load_state("load")

    def continue_to_addresses(self, customer: GuestCustomer) -> None:
        self.fill_personal_information(customer)
        self.accept_consents("customer_privacy", "psgdpr")
        self.submit_personal_information()
        self._wait_for_step("addresses")

    def continue_to_delivery(
        self, customer: GuestCustomer, id_country: int, state: str | None = None
    ) -> None:
        self.select_country(id_country)
        if state is not None:
            self.select_state(state)
        self.fill_address(customer)
        self.submit_address()
        self._wait_for_step("delivery")

    def continue_to_payment(self) -> None:
        self.submit_delivery()
        self._wait_for_step("payment")

    def wait_for_checkout(self) -> None:
        """The URL path is localised (e.g. /objednavka), so wait for the checkout form instead."""
        self._page.locator("#checkout-personal-information-step").wait_for()
