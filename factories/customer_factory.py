"""Local, fictitious registration inputs; nothing is created here (4.1, R-STATE-02).

The email is unique per CI run: ps-reg-<UTC date>-<run_id>@example.com (RFC 2606 domain, mail is
never delivered). Every generated value is registered for redaction (R-ART-06).
"""

import secrets
import string
from dataclasses import dataclass
from datetime import date
from typing import Final

from config.settings import REGISTRATION_EMAIL_DOMAIN, REGISTRATION_EMAIL_PREFIX
from support.redaction import register_personal_value

# The store expects the birth date as MM/DD/YYYY (chapter 3 risk); a fixed adult date is valid.
BIRTH_DATE: Final = date(1990, 1, 15)
BIRTH_DATE_FORMAT: Final = "%m/%d/%Y"
# The registration form requires 8-72 characters and a zxcvbn score of at least 3.
PASSWORD_LENGTH: Final = 24
_PASSWORD_ALPHABET: Final = string.ascii_letters + string.digits + "!#$%*+-.:=?@_"


def generate_password(length: int = PASSWORD_LENGTH) -> str:
    """Random password with lower, upper, digit and symbol characters."""
    while True:
        candidate = "".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(length))
        if (
            any(c.islower() for c in candidate)
            and any(c.isupper() for c in candidate)
            and any(c.isdigit() for c in candidate)
            and any(not c.isalnum() for c in candidate)
        ):
            return candidate


@dataclass(frozen=True, slots=True, repr=False)
class RegistrationCustomer:
    """Personal fields never appear in repr, so messages and Allure parameters stay clean."""

    gender_id: str
    first_name: str
    last_name: str
    email: str
    password: str
    birth_date: str

    def __repr__(self) -> str:
        return "RegistrationCustomer(alias='registration-customer')"


class CustomerFactory:
    """Creates the single registration customer of a run."""

    def __init__(self, run_id: str, utc_date: str) -> None:
        self._run_id = run_id
        self._utc_date = utc_date

    def create(self) -> RegistrationCustomer:
        customer = RegistrationCustomer(
            gender_id="1",
            first_name="Test",
            last_name="Registrant",
            email=(
                f"{REGISTRATION_EMAIL_PREFIX}-{self._utc_date}-{self._run_id}"
                f"@{REGISTRATION_EMAIL_DOMAIN}"
            ),
            password=generate_password(),
            birth_date=BIRTH_DATE.strftime(BIRTH_DATE_FORMAT),
        )
        for personal in (customer.email, customer.password, customer.birth_date):
            register_personal_value(personal)
        return customer
