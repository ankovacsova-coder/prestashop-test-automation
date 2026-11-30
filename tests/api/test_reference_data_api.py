"""Currencies and countries from the read-only API (4.1, increment 2)."""

from typing import Any

import pytest

from clients.prestashop_webservice_client import PrestaShopWebserviceClient
from support.api_values import is_true
from support.data_files import load_data

pytestmark = [pytest.mark.api, pytest.mark.p2, pytest.mark.regression]

_CATALOG = load_data("catalog")


@pytest.mark.parametrize("iso_code", _CATALOG["currencies"])
def test_baseline_currency_is_active(
    iso_code: str, webservice_client: PrestaShopWebserviceClient
) -> None:
    currencies = webservice_client.list_resources(
        "currencies",
        display=["id", "iso_code", "active"],
        filters={"iso_code": [iso_code]},
        limit=1,
    )

    assert len(currencies) == 1, f"Currency {iso_code} was not found (data issue)"
    assert is_true(currencies[0]["active"])


@pytest.mark.parametrize("iso_code", _CATALOG["countries"])
def test_baseline_country_is_active(
    iso_code: str, webservice_client: PrestaShopWebserviceClient
) -> None:
    countries: list[dict[str, Any]] = webservice_client.list_resources(
        "countries",
        display=["id", "iso_code", "active"],
        filters={"iso_code": [iso_code]},
        limit=1,
    )

    assert len(countries) == 1, f"Country {iso_code} was not found (data issue)"
    assert is_true(countries[0]["active"])
