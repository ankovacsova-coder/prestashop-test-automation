"""Approved products: active state, names, variants, and stock (R-PRE, increment 2).

Prices are not compared here: the API `price` excludes tax (R-API-05).
"""

from typing import Any

import pytest

from fixtures.api_fixtures import ProductApiData
from support.api_values import is_true, localized_values
from support.data_files import load_data
from support.stock import stock_problems, stock_rows_for

# Suite markers are per test: availability, variant and stock checks join pr_smoke (5.1).
pytestmark = [pytest.mark.api, pytest.mark.p1]

PRODUCT_KEYS = [product["key"] for product in load_data("products")["products"]]


def _quantity(row: dict[str, Any]) -> int:
    return int(row["quantity"])


@pytest.mark.smoke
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


@pytest.mark.regression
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


@pytest.mark.smoke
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


@pytest.mark.smoke
@pytest.mark.parametrize("key", PRODUCT_KEYS)
def test_stock_of_the_approved_variant_covers_min_stock(
    key: str,
    approved_products: dict[str, dict[str, Any]],
    product_api_data: dict[str, ProductApiData],
) -> None:
    expected = approved_products[key]

    problems = stock_problems(expected, product_api_data[key].stock_rows)

    assert not problems, f"{problems} (data issue)"


@pytest.mark.regression
@pytest.mark.parametrize("key", PRODUCT_KEYS)
def test_variant_attribute_value_matches_baseline(
    key: str,
    approved_products: dict[str, dict[str, Any]],
    product_api_data: dict[str, ProductApiData],
) -> None:
    expected = approved_products[key]

    option_value_ids = product_api_data[key].option_value_ids

    expected_ids = (
        [] if expected["attribute_value_id"] is None else [expected["attribute_value_id"]]
    )
    assert option_value_ids == expected_ids


@pytest.mark.regression
@pytest.mark.parametrize("key", PRODUCT_KEYS)
def test_product_stock_total_equals_the_sum_of_its_combinations(
    key: str,
    product_api_data: dict[str, ProductApiData],
) -> None:
    data = product_api_data[key]
    total_rows = stock_rows_for(data.stock_rows, 0)
    combination_rows = [row for row in data.stock_rows if int(row["id_product_attribute"]) != 0]

    assert len(total_rows) == 1, f"Expected one total stock row for {key} (data issue)"
    if combination_rows:
        assert _quantity(total_rows[0]) == sum(_quantity(row) for row in combination_rows)
