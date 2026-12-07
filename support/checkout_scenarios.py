"""Typed access to the recorded checkout baseline (R-PRE-03) in `data/checkout-scenarios.json`."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from pages.locale import Locale
from support.data_files import load_data
from support.money import money

Outcome = Literal["review", "no_payment_method", "no_carrier"]
CustomerType = Literal["guest", "registered"]


@dataclass(frozen=True, slots=True)
class Carrier:
    name: str
    price: Decimal


@dataclass(frozen=True, slots=True)
class CheckoutScenario:
    id: str
    locale: Locale
    currency: str
    customer_type: CustomerType
    iso_code: str
    id_country: int
    state: str | None
    outcome: Outcome
    subtotal: Decimal | None
    carriers: tuple[Carrier, ...]
    selected_carrier: str | None
    payment_modules: tuple[str, ...]
    selected_payment: str | None

    def carrier_price(self, name: str) -> Decimal:
        return next(carrier.price for carrier in self.carriers if carrier.name == name)


@dataclass(frozen=True, slots=True)
class AddressRule:
    iso_code: str
    id_country: int
    has_state_selector: bool
    accepted_postcode_example: str
    rejected_postcode_examples: tuple[str, ...]


def _scenario(raw: dict[str, Any]) -> CheckoutScenario:
    return CheckoutScenario(
        id=raw["id"],
        locale=raw["locale"],
        currency=raw["currency"],
        customer_type=raw["customer_type"],
        iso_code=raw["country"]["iso_code"],
        id_country=raw["country"]["id_country"],
        state=raw["country"]["state"],
        outcome=raw["outcome"],
        subtotal=None if raw["subtotal"] is None else money(raw["subtotal"]),
        carriers=tuple(Carrier(item["name"], money(item["price"])) for item in raw["carriers"]),
        selected_carrier=raw["selected_carrier"],
        payment_modules=tuple(raw["payment_modules"]),
        selected_payment=raw["selected_payment"],
    )


def load_checkout_scenarios(
    customer_type: CustomerType | None = None,
) -> dict[str, CheckoutScenario]:
    """All scenarios, or only those of one customer type (guest tests select `guest`)."""
    data = load_data("checkout-scenarios")
    scenarios = (_scenario(raw) for raw in data["scenarios"])
    return {
        scenario.id: scenario
        for scenario in scenarios
        if customer_type is None or scenario.customer_type == customer_type
    }


def load_address_rules() -> dict[str, AddressRule]:
    data = load_data("checkout-scenarios")
    return {
        raw["iso_code"]: AddressRule(
            iso_code=raw["iso_code"],
            id_country=raw["id_country"],
            has_state_selector=raw["has_state_selector"],
            accepted_postcode_example=raw["accepted_postcode_example"],
            rejected_postcode_examples=tuple(raw["rejected_postcode_examples"]),
        )
        for raw in data["address_rules"]
    }
