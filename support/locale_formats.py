"""Price format rules per language and currency (localisation tests only)."""

import re
from dataclasses import dataclass
from typing import Any

from support.data_files import load_data


@dataclass(frozen=True, slots=True)
class PriceFormat:
    locale: str
    currency: str
    symbol: str
    symbol_position: str
    symbol_space: bool
    decimal_separator: str

    def pattern(self) -> re.Pattern[str]:
        """Matches a whole displayed price such as `Kč34.75` or `34,75 Kč`."""
        gap = r"[\s\xa0]" if self.symbol_space else ""
        amount = rf"\d+{re.escape(self.decimal_separator)}\d{{2}}"
        symbol = re.escape(self.symbol)
        text = (
            f"{symbol}{gap}{amount}"
            if self.symbol_position == "before"
            else f"{amount}{gap}{symbol}"
        )
        return re.compile(rf"^{text}$")

    def matches(self, displayed: str) -> bool:
        return self.pattern().match(displayed.strip()) is not None


def load_price_formats() -> dict[tuple[str, str], PriceFormat]:
    data: dict[str, Any] = load_data("locale-expectations")
    return {(raw["locale"], raw["currency"]): PriceFormat(**raw) for raw in data["formats"]}
