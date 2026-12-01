"""Personal fields never reach repr, hence never pytest messages or Allure parameters (R-ART-06)."""

from factories.address_factory import GuestFactory
from support.redaction import clear_personal_values, redact_text


def test_repr_shows_only_an_alias() -> None:
    customer = GuestFactory("run1", "20260101").create()
    text = f"{customer!r} {customer}"
    for value in (customer.email, customer.address, customer.postcode, customer.city):
        assert value not in text
    assert "guest-customer" in text


def test_created_personal_values_are_registered_for_redaction() -> None:
    clear_personal_values()
    customer = GuestFactory("run1", "20260101").create()
    redacted = redact_text(f"{customer.email} {customer.address}", [])
    assert customer.email not in redacted
    assert customer.address not in redacted
    clear_personal_values()
