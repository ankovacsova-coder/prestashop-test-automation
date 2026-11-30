"""Normalisation of PrestaShop JSON values, whose types are inconsistent (`"1"` versus `1`)."""

from typing import Any


def is_true(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true"}


def localized_values(value: Any) -> dict[int, str]:
    """Convert `[{"id": language_id, "value": text}, ...]` to `{language_id: text}`."""
    if not isinstance(value, list):
        return {}
    return {int(entry["id"]): str(entry["value"]) for entry in value}
