"""Registration inputs: unique email, MM/DD/YYYY birth date, alias repr (R-STATE-02, R-ART-06)."""

import re
from datetime import datetime

from factories.customer_factory import CustomerFactory, generate_password
from support.redaction import clear_personal_values, redact_text


def test_email_follows_the_registration_format() -> None:
    customer = CustomerFactory("123456789", "2026-12-07").create()
    assert customer.email == "ps-reg-2026-12-07-123456789@example.com"


def test_birth_date_is_mm_dd_yyyy() -> None:
    birth_date = CustomerFactory("1", "2026-12-07").create().birth_date
    assert re.fullmatch(r"\d{2}/\d{2}/\d{4}", birth_date)
    parsed = datetime.strptime(birth_date, "%m/%d/%Y")
    assert parsed.month <= 12
    assert parsed.year < 2008  # adult


def test_password_meets_the_form_rules_and_is_random() -> None:
    passwords = {generate_password() for _ in range(20)}
    assert len(passwords) == 20
    for password in passwords:
        assert 8 <= len(password) <= 72
        assert any(c.islower() for c in password)
        assert any(c.isupper() for c in password)
        assert any(c.isdigit() for c in password)
        assert any(not c.isalnum() for c in password)


def test_repr_shows_only_an_alias() -> None:
    customer = CustomerFactory("run1", "2026-12-07").create()
    text = f"{customer!r} {customer}"
    for value in (customer.email, customer.password, customer.birth_date):
        assert value not in text
    assert "registration-customer" in text


def test_generated_values_are_registered_for_redaction() -> None:
    clear_personal_values()
    customer = CustomerFactory("run1", "2026-12-07").create()
    redacted = redact_text(f"{customer.email} {customer.password} {customer.birth_date}", [])
    for value in (customer.email, customer.password, customer.birth_date):
        assert value not in redacted
    clear_personal_values()
