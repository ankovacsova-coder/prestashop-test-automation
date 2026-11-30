"""Unit tests for the guest factory, scenario baseline, locale formats, and i18n parity."""

import re
from dataclasses import fields
from decimal import Decimal

import pytest

from factories.address_factory import GuestFactory
from i18n.cs_cz import TEXTS as CS_TEXTS
from i18n.en_us import TEXTS as EN_TEXTS
from i18n.texts import LocaleTexts
from support.checkout_scenarios import load_address_rules, load_checkout_scenarios
from support.ids import new_run_id, utc_date
from support.locale_formats import load_price_formats
from support.money import parse_shipping_price


def test_guest_emails_are_unique_fictitious_and_dated() -> None:
    factory = GuestFactory("abc12345", "2026-01-31")
    emails = [factory.create().email for _ in range(3)]

    assert len(set(emails)) == 3
    assert all(re.fullmatch(r"ps-guest-2026-01-31-abc12345-\d+@example\.com", e) for e in emails)


def test_run_ids_differ_and_date_has_iso_format() -> None:
    assert new_run_id() != new_run_id()
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", utc_date())


@pytest.mark.parametrize(
    ("text", "expected"),
    [("Free", "0.00"), ("Zdarma", "0.00"), ("$7.00", "7.00"), ("8,47 Kč", "8.47")],
)
def test_parse_shipping_price(text: str, expected: str) -> None:
    assert parse_shipping_price(text) == Decimal(expected)


def test_scenarios_are_consistent() -> None:
    scenarios = load_checkout_scenarios()
    rules = load_address_rules()
    for scenario in scenarios.values():
        if scenario.outcome == "review":
            assert scenario.selected_payment in scenario.payment_modules
        if scenario.selected_carrier is not None:
            assert scenario.carrier_price(scenario.selected_carrier) >= 0
        else:
            assert scenario.outcome == "no_carrier"
    assert rules["US"].has_state_selector
    assert not rules["CZ"].has_state_selector


@pytest.mark.parametrize(
    ("locale", "currency", "good", "bad"),
    [
        ("en", "CZK", "Kč34.75", "34,75 Kč"),
        ("cs", "EUR", "1,43 €", "€1.43"),
        ("cs", "EUR", "1,79\xa0€", "1,4 €"),
    ],
)
def test_price_format_matching(locale: str, currency: str, good: str, bad: str) -> None:
    price_format = load_price_formats()[(locale, currency)]

    assert price_format.matches(good)
    assert not price_format.matches(bad)


def test_price_formats_cover_every_locale_currency_pair() -> None:
    assert set(load_price_formats()) == {
        (locale, currency) for locale in ("en", "cs") for currency in ("CZK", "EUR", "USD")
    }


def test_locale_texts_are_complete_and_differ() -> None:
    for field in fields(LocaleTexts):
        assert getattr(EN_TEXTS, field.name)
        assert getattr(CS_TEXTS, field.name)
        assert getattr(EN_TEXTS, field.name) != getattr(CS_TEXTS, field.name)
