"""Unit tests of Decimal price handling (4.1, R-PRE-03)."""

from decimal import Decimal

import pytest

from support.money import money, parse_money, sum_money


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Kč34.75", "34.75"),
        ("34,75\xa0Kč", "34.75"),
        ("69,50 Kč", "69.50"),
        ("€1.43", "1.43"),
        ("1,43\xa0€", "1.43"),
        ("$1.58", "1.58"),
        ("Kč1,234.50", "1234.50"),
        ("1.234,50 €", "1234.50"),
        ("1,234 Kč", "1234.00"),
        ("\n Kč69.50 \n", "69.50"),
    ],
)
def test_parse_money_reads_english_and_czech_formats(text: str, expected: str) -> None:
    assert parse_money(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["", "Free", "Kč"])
def test_parse_money_rejects_text_without_an_amount(text: str) -> None:
    with pytest.raises(ValueError, match="No amount"):
        parse_money(text)


def test_money_rounds_half_up_to_cents() -> None:
    assert money("34.745") == Decimal("34.75")
    assert money(Decimal("2.5")) == Decimal("2.50")


def test_line_total_is_exact_unlike_floats() -> None:
    assert money(parse_money("Kč34.75") * 2) == parse_money("Kč69.50")
    assert sum_money([Decimal("0.10"), Decimal("0.20")]) == Decimal("0.30")


def test_sum_of_nothing_is_zero() -> None:
    assert sum_money([]) == Decimal("0.00")
