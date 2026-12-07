"""Journey from a prepared checkout to order review before confirmation (4.2).

The flow only performs actions; the test decides whether the result is correct. It never
confirms an order (R-STATE-03): only the order-confirmation test calls `confirm_order()`.
Negative scenarios use the CheckoutPage step methods directly.
"""

from factories.address_factory import GuestCustomer
from pages.checkout_page import CheckoutPage
from support.checkout_scenarios import CheckoutScenario, CustomerType


class CheckoutFlow:
    def __init__(self, checkout: CheckoutPage) -> None:
        self._checkout = checkout

    def prepare_order(self, customer: GuestCustomer, scenario: CheckoutScenario) -> None:
        """Guest information -> address -> shipping -> offline payment and terms (order review)."""
        _require_review(scenario, "guest")
        checkout = self._checkout
        checkout.continue_to_addresses(customer)
        checkout.continue_to_delivery(customer, scenario.id_country, scenario.state)
        self._select_shipping_and_payment(scenario)

    def prepare_signed_in_order(self, scenario: CheckoutScenario) -> None:
        """Signed-in customer at the addresses step: saved address -> shipping -> offline payment
        and terms (order review). Uses the saved address as it is; never creates or edits one.

        Deviation from 4.2 (l. 294): a separate method instead of a customer-type parameter.
        """
        _require_review(scenario, "registered")
        self._checkout.confirm_saved_address()
        self._select_shipping_and_payment(scenario)

    def _select_shipping_and_payment(self, scenario: CheckoutScenario) -> None:
        assert scenario.selected_carrier is not None
        assert scenario.selected_payment is not None
        checkout = self._checkout
        checkout.select_carrier(scenario.selected_carrier)
        checkout.continue_to_payment()
        checkout.select_payment(scenario.selected_payment)
        checkout.accept_terms()


def _require_review(scenario: CheckoutScenario, customer_type: CustomerType) -> None:
    if scenario.selected_carrier is None or scenario.selected_payment is None:
        raise ValueError(f"Scenario {scenario.id} does not lead to order review")
    if scenario.customer_type != customer_type:
        raise ValueError(f"Scenario {scenario.id} is not a {customer_type} scenario")
