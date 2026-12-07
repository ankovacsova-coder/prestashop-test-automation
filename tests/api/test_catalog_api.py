"""Categories and the products schema (read-only API, increment 2)."""

from typing import Any

import pytest

from clients.prestashop_webservice_client import PrestaShopWebserviceClient
from support.api_values import is_true, localized_values
from support.data_files import load_data

# Suite markers are per test: the products schema check joins pr_smoke (5.1).
pytestmark = [pytest.mark.api, pytest.mark.p2]

CATEGORY_IDS = [category["id"] for category in load_data("catalog")["categories"]]


@pytest.mark.regression
@pytest.mark.parametrize("category_id", CATEGORY_IDS)
def test_baseline_category_is_active_with_expected_names(
    category_id: int,
    webservice_client: PrestaShopWebserviceClient,
    catalog_data: dict[str, Any],
) -> None:
    expected = next(item for item in catalog_data["categories"] if item["id"] == category_id)

    categories = webservice_client.list_resources(
        "categories",
        display=["id", "active", "name"],
        filters={"id": [category_id]},
        limit=1,
    )

    assert len(categories) == 1, f"Category {category_id} was not found (data issue)"
    assert is_true(categories[0]["active"])
    names = localized_values(categories[0]["name"])
    for language, name in expected["names"].items():
        assert names.get(catalog_data["languages"][language]) == name


@pytest.mark.smoke
def test_products_schema_exposes_the_fields_used_by_the_tests(
    webservice_client: PrestaShopWebserviceClient, catalog_data: dict[str, Any]
) -> None:
    schema = webservice_client.get_resource_schema("products")

    product = schema.find("product")
    assert product is not None, "The products schema has no <product> element"
    fields = {child.tag for child in product}
    missing = set(catalog_data["products_schema_fields"]) - fields
    assert not missing, f"Fields missing from the products schema: {sorted(missing)}"
