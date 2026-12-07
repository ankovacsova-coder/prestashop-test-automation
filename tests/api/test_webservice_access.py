"""Webservice availability and the permissions of the read-only key (R-API, increment 1)."""

import pytest

from clients.prestashop_webservice_client import (
    PrestaShopWebserviceClient,
    ResourcePermissions,
    WebserviceHttpError,
)
from config.settings import Secret, Settings

# Suite markers are per test: /api/ availability joins pr_smoke (5.1).
pytestmark = [pytest.mark.api, pytest.mark.p1]

# Confirmed GET resources (4.2); `customers` is exposed too but excluded from the suite (R-API-04).
EXPECTED_RESOURCES = frozenset(
    {
        "products",
        "combinations",
        "stock_availables",
        "categories",
        "currencies",
        "countries",
        "carriers",
        "manufacturers",
        "product_options",
        "product_option_values",
        "search",
    }
)


@pytest.mark.smoke
def test_api_root_lists_the_resources_exposed_for_the_key(
    api_root: dict[str, ResourcePermissions],
) -> None:
    missing = EXPECTED_RESOURCES - set(api_root)

    assert not missing, f"Resources missing from the /api/ root: {sorted(missing)}"


@pytest.mark.regression
@pytest.mark.parametrize("resource", sorted(EXPECTED_RESOURCES))
def test_expected_resource_permits_get(
    api_root: dict[str, ResourcePermissions], resource: str
) -> None:
    permissions = api_root.get(resource)

    assert permissions is not None, f"{resource} is not exposed"
    assert permissions.get, f"GET is not permitted on {resource}"


@pytest.mark.regression
def test_key_permits_no_write_operation_on_any_resource(
    api_root: dict[str, ResourcePermissions],
) -> None:
    writable = sorted(name for name, permissions in api_root.items() if not permissions.read_only)

    assert not writable, f"Resources with a write permission: {writable}"


@pytest.mark.regression
def test_invalid_key_is_rejected(settings: Settings) -> None:
    client = PrestaShopWebserviceClient(settings.api_url, Secret("invalid-dummy-key"))
    try:
        with pytest.raises(WebserviceHttpError) as rejected:
            client.get_api_root()
    finally:
        client.close()

    assert rejected.value.status == 401
