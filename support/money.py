"""Decimal handling of displayed prices (4.1, R-PRE-03); floats are never used for money."""

import re
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal
from typing import Final

_CENT: Final = Decimal("0.01")
_NON_NUMERIC: Final = re.compile(r"[^0-9.,]")


def money(value: str | int | Decimal) -> Decimal:
    """Normalise a value to two decimal places (half-up) for exact comparison."""
    return Decimal(value).quantize(_CENT, rounding=ROUND_HALF_UP)


def parse_money(text: str) -> Decimal:
    """Parse a displayed price such as `Kč34.75`, `34,75 Kč`, `1,43 €`, or `$1,234.50`.

    With both separators the last one is the decimal separator. A single comma followed by one
    or two digits is decimal, otherwise it groups thousands; a single dot is always decimal.
    """
    cleaned = _NON_NUMERIC.sub("", text).strip(".,")
    if not any(char.isdigit() for char in cleaned):
        raise ValueError(f"No amount found in {text!r}")
    if "," in cleaned and "." in cleaned:
        decimal_separator = "," if cleaned.rfind(",") > cleaned.rfind(".") else "."
    elif "," in cleaned:
        decimal_separator = "," if len(cleaned.rsplit(",", 1)[1]) in (1, 2) else ""
        if cleaned.count(",") > 1:
            decimal_separator = ""
    else:
        decimal_separator = "." if cleaned.count(".") == 1 else ""
    thousands = "," if decimal_separator == "." else "." if decimal_separator == "," else ",."
    for char in thousands:
        cleaned = cleaned.replace(char, "")
    if decimal_separator == ",":
        cleaned = cleaned.replace(",", ".")
    return money(Decimal(cleaned))


def parse_shipping_price(text: str) -> Decimal:
    """Parse a carrier price; a label without an amount (`Free`, `Zdarma`) is zero."""
    if not any(char.isdigit() for char in text):
        return money(0)
    return parse_money(text)


def sum_money(values: Iterable[Decimal]) -> Decimal:
    return money(sum(values, Decimal(0)))
