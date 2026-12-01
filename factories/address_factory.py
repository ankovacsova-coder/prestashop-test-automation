"""Local, fictitious guest inputs; nothing is created through API or UI here (4.1)."""

import itertools
from dataclasses import dataclass
from typing import Final

from config.settings import GUEST_EMAIL_DOMAIN, GUEST_EMAIL_PREFIX
from support.redaction import register_personal_value

# Valid-looking fictitious postcodes per country (ISO code).
VALID_POSTCODES: Final = {"CZ": "110 00", "US": "10001", "FR": "75001", "GB": "SW1A 1AA"}


@dataclass(frozen=True, slots=True, repr=False)
class GuestCustomer:
    """Personal fields never appear in repr, so messages and Allure parameters stay clean."""

    first_name: str
    last_name: str
    email: str
    address: str
    city: str
    postcode: str

    def __repr__(self) -> str:
        return "GuestCustomer(alias='guest-customer')"


class GuestFactory:
    """Creates guests with an email unique per run and per call."""

    def __init__(self, run_id: str, utc_date: str) -> None:
        self._run_id = run_id
        self._utc_date = utc_date
        self._counter = itertools.count(1)

    def create(self, country_iso: str = "CZ") -> GuestCustomer:
        number = next(self._counter)
        customer = GuestCustomer(
            first_name="Test",
            last_name="Guest",
            email=(
                f"{GUEST_EMAIL_PREFIX}-{self._utc_date}-{self._run_id}-{number}"
                f"@{GUEST_EMAIL_DOMAIN}"
            ),
            address="Testovaci 1",
            city="Praha",
            postcode=VALID_POSTCODES[country_iso],
        )
        for personal in (customer.email, customer.address, customer.postcode):
            register_personal_value(personal)
        return customer
