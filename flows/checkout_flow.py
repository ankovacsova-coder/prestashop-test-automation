"""Journey from a prepared checkout to order review before confirmation (4.2).

The flow only performs actions; the test decides whether the result is correct. It never
confirms an order (R-STATE-03). Negative scenarios use the CheckoutPage step methods directly.
"""

from factories.address_factory import GuestCustomer
from pages.checkout_page import CheckoutPage
from support.checkout_scenarios import CheckoutScenario


class CheckoutFlow:
    def __init__(self, checkout: CheckoutPage) -> None:
        self._checkout = checkout

    def prepare_order(self, customer: GuestCustomer, scenario: CheckoutScenario) -> None:
        """Guest information -> address -> shipping -> offline payment and terms (order review)."""
        if scenario.selected_carrier is None or scenario.selected_payment is None:
            raise ValueError(f"Scenario {scenario.id} does not lead to order review")
        checkout = self._checkout
        checkout.continue_to_addresses(customer)
        checkout.continue_to_delivery(customer, scenario.id_country, scenario.state)
        checkout.select_carrier(scenario.selected_carrier)
        checkout.continue_to_payment()
        checkout.select_payment(scenario.selected_payment)
        checkout.accept_terms()
