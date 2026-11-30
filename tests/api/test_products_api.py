"""Approved products: active state, names, variants, and stock (R-PRE, increment 2).

Prices are not compared here: the API `price` excludes tax (R-API-05).
"""

from typing import Any

import pytest

from fixtures.api_fixtures import ProductApiData
from support.api_values import is_true, localized_values
from support.data_files import load_data

pytestmark = [pytest.mark.api, pytest.mark.p1, pytest.mark.regression]

PRODUCT_KEYS = [product["key"] for product in load_data("products")["products"]]


def _quantity(row: dict[str, Any]) -> int:
    return int(row["quantity"])


def _stock_row(data: ProductApiData, id_product_attribute: int) -> list[dict[str, Any]]:
    return [
        row for row in data.stock_rows if int(row["id_product_attribute"]) == id_product_attribute
    ]


@pytest.mark.parametrize("key", PRODUCT_KEYS)
def test_approved_product_exists_and_is_active(
    key: str,
    approved_products: dict[str, dict[str, Any]],
    product_api_data: dict[str, ProductApiData],
) -> None:
    expected = approved_products[key]

    products = product_api_data[key].products

    assert len(products) == 1, f"Approved product {key} was not found (data issue)"
    assert int(products[0]["id"]) == expected["id_product"]
    assert is_true(products[0]["active"]), f"Approved product {key} is not active (data issue)"


@pytest.mark.parametrize("key", PRODUCT_KEYS)
@pytest.mark.parametrize("language", ["en", "cs"])
def test_product_name_matches_baseline_in_each_language(
    key: str,
    language: str,
    approved_products: dict[str, dict[str, Any]],
    catalog_data: dict[str, Any],
    product_api_data: dict[str, ProductApiData],
) -> None:
    products = product_api_data[key].products
    assert len(products) == 1, f"Approved product {key} was not found (data issue)"

    names = localized_values(products[0]["name"])

    assert (
        names.get(catalog_data["languages"][language])
        == approved_products[key]["api_names"][language]
    )


@pytest.mark.parametrize("key", PRODUCT_KEYS)
def test_product_variant_matches_baseline(
    key: str,
    approved_products: dict[str, dict[str, Any]],
    product_api_data: dict[str, ProductApiData],
) -> None:
    expected = approved_products[key]
    combinations = product_api_data[key].combinations

    assert all(
        int(combination["id_product"]) == expected["id_product"] for combination in combinations
    )
    combination_ids = {int(combination["id"]) for combination in combinations}
    if expected["id_product_attribute"] == 0:
        assert not combination_ids, f"Product {key} was approved without combinations"
    else:
        assert expected["id_product_attribute"] in combination_ids


@pytest.mark.parametrize("key", PRODUCT_KEYS)
def test_stock_of_the_approved_variant_covers_min_stock(
    key: str,
    approved_products: dict[str, dict[str, Any]],
    product_api_data: dict[str, ProductApiData],
) -> None:
    expected = approved_products[key]

    rows = _stock_row(product_api_data[key], expected["id_product_attribute"])

    assert len(rows) == 1, f"Expected one stock row for {key}, found {len(rows)} (data issue)"
    assert not is_true(rows[0]["depends_on_stock"]), (
        f"Stock of {key} depends on advanced stock management; quantity is not authoritative"
    )
    assert _quantity(rows[0]) >= expected["min_stock"], (
        f"Stock of {key} is {_quantity(rows[0])}, below min_stock {expected['min_stock']}"
    )


@pytest.mark.parametrize("key", PRODUCT_KEYS)
def test_product_stock_total_equals_the_sum_of_its_combinations(
    key: str,
    product_api_data: dict[str, ProductApiData],
) -> None:
    data = product_api_data[key]
    total_rows = _stock_row(data, 0)
    combination_rows = [row for row in data.stock_rows if int(row["id_product_attribute"]) != 0]

    assert len(total_rows) == 1, f"Expected one total stock row for {key} (data issue)"
    if combination_rows:
        assert _quantity(total_rows[0]) == sum(_quantity(row) for row in combination_rows)
