"""Fixtures for read-only API tests (4.2, R-API, R-PRE-02).

The key is required lazily, only when a fixture that needs it is first used (4.3).
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest

from clients.prestashop_webservice_client import PrestaShopWebserviceClient, ResourcePermissions
from config.settings import (
    PRESTASHOP_READ_API_KEY_VAR,
    ConfigurationError,
    Settings,
    require_secret,
)
from support.data_files import load_data


@dataclass(frozen=True, slots=True)
class ProductApiData:
    """One consistent snapshot of an approved product: all its stock rows come from one request."""

    products: list[dict[str, Any]]
    combinations: list[dict[str, Any]]
    stock_rows: list[dict[str, Any]]
    option_value_ids: list[int]


@pytest.fixture(scope="session")
def webservice_client(settings: Settings) -> Iterator[PrestaShopWebserviceClient]:
    try:
        key = require_secret(PRESTASHOP_READ_API_KEY_VAR)
    except ConfigurationError as error:
        pytest.exit(str(error), returncode=pytest.ExitCode.USAGE_ERROR)
    client = PrestaShopWebserviceClient(settings.api_url, key)
    yield client
    client.close()


@pytest.fixture(scope="session")
def api_root(webservice_client: PrestaShopWebserviceClient) -> dict[str, ResourcePermissions]:
    return webservice_client.get_api_root()


@pytest.fixture(scope="session")
def catalog_data() -> dict[str, Any]:
    data: dict[str, Any] = load_data("catalog")
    return data


@pytest.fixture(scope="session")
def approved_products() -> dict[str, dict[str, Any]]:
    data = load_data("products")
    return {product["key"]: product for product in data["products"]}


@pytest.fixture(scope="session")
def product_api_data(
    webservice_client: PrestaShopWebserviceClient,
    approved_products: dict[str, dict[str, Any]],
) -> dict[str, ProductApiData]:
    """Minimal `display` fields only; a missing record is reported by the tests as a data issue."""
    snapshots: dict[str, ProductApiData] = {}
    for key, product in approved_products.items():
        id_product = product["id_product"]
        id_product_attribute = product["id_product_attribute"]
        combinations = webservice_client.list_resources(
            "combinations",
            display=["id", "id_product"],
            filters={"id_product": [id_product]},
        )
        snapshots[key] = ProductApiData(
            products=webservice_client.list_resources(
                "products",
                display=["id", "active", "name", "id_default_combination"],
                filters={"id": [id_product]},
                limit=1,
            ),
            combinations=combinations,
            stock_rows=webservice_client.list_resources(
                "stock_availables",
                display=[
                    "id_product",
                    "id_product_attribute",
                    "quantity",
                    "depends_on_stock",
                    "out_of_stock",
                ],
                filters={"id_product": [id_product]},
            ),
            option_value_ids=_option_value_ids(
                webservice_client, id_product_attribute, combinations
            ),
        )
    return snapshots


def _option_value_ids(
    client: PrestaShopWebserviceClient,
    id_product_attribute: int,
    combinations: list[dict[str, Any]],
) -> list[int]:
    """Attribute-value ids of the approved combination; a missing combination is a data issue."""
    if id_product_attribute not in {int(combination["id"]) for combination in combinations}:
        return []
    associations = client.get_record("combinations", id_product_attribute).get("associations", {})
    return [int(value["id"]) for value in associations.get("product_option_values", [])]
