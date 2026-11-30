"""Fixtures for UI tests that need approved data (4.2, R-PRE-02)."""

from dataclasses import dataclass
from typing import Any, Final

import pytest

from fixtures.api_fixtures import ProductApiData
from support.stock import product_problems, stock_problems

SMOKE_PRODUCT_KEY: Final = "sweater"


@dataclass(frozen=True, slots=True)
class ProductInStock:
    key: str
    id_product: int
    id_product_attribute: int
    attribute_value_id: int | None
    search_term: str
    min_stock: int
    api_name_en: str
    ui_prices: dict[str, dict[str, str | None]]


@pytest.fixture
def product_in_stock(
    approved_products: dict[str, dict[str, Any]],
    product_api_data: dict[str, ProductApiData],
) -> ProductInStock:
    """The approved smoke product, verified through the API; otherwise a test-data failure."""
    expected = approved_products[SMOKE_PRODUCT_KEY]
    data = product_api_data[SMOKE_PRODUCT_KEY]
    problems = [
        *product_problems(expected, data.products, data.combinations),
        *stock_problems(expected, data.stock_rows),
    ]
    if expected["attribute_value_id"] is not None and data.option_value_ids != [
        expected["attribute_value_id"]
    ]:
        problems.append(
            f"Combination {expected['id_product_attribute']} of {SMOKE_PRODUCT_KEY} has "
            f"attribute values {data.option_value_ids}, expected {expected['attribute_value_id']}"
        )
    if problems:
        pytest.fail(f"Test-data failure (R-PRE-02): {'; '.join(problems)}", pytrace=False)
    return ProductInStock(
        key=expected["key"],
        id_product=expected["id_product"],
        id_product_attribute=expected["id_product_attribute"],
        attribute_value_id=expected["attribute_value_id"],
        search_term=expected["search_term"],
        min_stock=expected["min_stock"],
        api_name_en=expected["api_names"]["en"],
        ui_prices=expected["ui_prices"],
    )
