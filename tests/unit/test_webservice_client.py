"""Unit tests of the read-only client with `httpx.MockTransport`; no request reaches the shop."""

import base64
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from clients.prestashop_webservice_client import (
    ForbiddenOperationError,
    PrestaShopWebserviceClient,
    WebserviceHttpError,
    WebserviceTransportError,
)
from config.settings import API_MAX_PARALLEL_REQUESTS, Secret

API_URL = "https://shop.invalid/api/"
KEY = "dummy-api-key-for-unit-tests"
BODY_MARKER = "response-body-marker"

ROOT_XML = """<?xml version="1.0" encoding="UTF-8"?>
<prestashop xmlns:xlink="http://www.w3.org/1999/xlink"><api shopName="PrestaShop">
<products get="true" put="false" post="false" patch="false" delete="false"/>
<currencies get="true" put="false" post="false" patch="false" delete="false"/>
<carriers get="false" put="false" post="false" patch="false" delete="false"/>
<customers get="true" put="false" post="false" patch="false" delete="false"/>
<orders get="true" put="false" post="false" patch="false" delete="false"/>
<categories get="true" put="true" post="false" patch="false" delete="false"/>
</api></prestashop>"""

Handler = Callable[[httpx.Request], httpx.Response]


class Recorder:
    def __init__(self, handler: Handler | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self._handler = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self._handler is not None:
            return self._handler(request)
        if request.url.path == "/api/":
            return httpx.Response(200, text=ROOT_XML)
        return httpx.Response(200, json={"products": [{"id": 2}]})


def make_client(recorder: Recorder, **kwargs: int) -> PrestaShopWebserviceClient:
    return PrestaShopWebserviceClient(
        API_URL, Secret(KEY), transport=httpx.MockTransport(recorder), **kwargs
    )


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "post", "HEAD", "OPTIONS"])
def test_non_get_method_fails_locally_before_any_request(method: str) -> None:
    recorder = Recorder()
    client = make_client(recorder)

    with pytest.raises(ForbiddenOperationError):
        client.request(method, "products")

    assert recorder.requests == []


def test_key_is_sent_only_in_the_authorization_header() -> None:
    recorder = Recorder()
    client = make_client(recorder)

    client.list_resources("products", display=["id"], filters={"id": [2]})

    expected = "Basic " + base64.b64encode(f"{KEY}:".encode()).decode()
    assert len(recorder.requests) == 2
    for request in recorder.requests:
        assert request.headers["Authorization"] == expected
        assert KEY not in str(request.url)
        assert request.url.query.decode().count(KEY) == 0


def test_request_is_built_from_display_filters_and_limit() -> None:
    recorder = Recorder()
    client = make_client(recorder)

    client.list_resources("products", display=["id", "active"], filters={"id": [2, 4]}, limit=5)

    params = dict(recorder.requests[-1].url.params)
    assert params == {
        "output_format": "JSON",
        "display": "[id,active]",
        "filter[id]": "[2|4]",
        "limit": "5",
    }


def test_root_is_read_once_before_the_first_resource_request() -> None:
    recorder = Recorder()
    client = make_client(recorder)

    client.list_resources("products", display=["id"])
    client.list_resources("currencies", display=["id"])

    paths = [request.url.path for request in recorder.requests]
    assert paths == ["/api/", "/api/products", "/api/currencies"]


def test_root_permissions_are_parsed() -> None:
    client = make_client(Recorder())

    root = client.get_api_root()

    assert root["products"].read_only
    assert not root["carriers"].get
    assert root["categories"].get
    assert not root["categories"].read_only


@pytest.mark.parametrize(
    "resource",
    ["customers", "addresses", "orders", "order_details", "customer_threads", "carts"],
)
def test_personal_data_resources_are_refused_without_a_request(resource: str) -> None:
    recorder = Recorder()
    client = make_client(recorder)

    with pytest.raises(ForbiddenOperationError):
        client.list_resources(resource, display=["id"])

    assert recorder.requests == []


@pytest.mark.parametrize("resource", ["manufacturers", "carriers"])
def test_resource_not_exposed_for_get_is_refused(resource: str) -> None:
    recorder = Recorder()
    client = make_client(recorder)

    with pytest.raises(ForbiddenOperationError):
        client.list_resources(resource, display=["id"])

    assert [request.url.path for request in recorder.requests] == ["/api/"]


@pytest.mark.parametrize("resource", ["../customers", "Products", "products?x=1", ""])
def test_malformed_resource_name_is_refused(resource: str) -> None:
    recorder = Recorder()
    client = make_client(recorder)

    with pytest.raises(ForbiddenOperationError):
        client.list_resources(resource, display=["id"])

    assert recorder.requests == []


@pytest.mark.parametrize("display", [[], ["full"], ["id", "full"], ["id]&x=[a"]])
def test_display_must_be_an_explicit_field_list(display: list[str]) -> None:
    recorder = Recorder()
    client = make_client(recorder)

    with pytest.raises(ForbiddenOperationError):
        client.list_resources("products", display=display)

    assert [request.url.path for request in recorder.requests] == ["/api/"]


@pytest.mark.parametrize("limit", [0, -1, 101])
def test_limit_outside_the_allowed_range_is_refused(limit: int) -> None:
    client = make_client(Recorder())

    with pytest.raises(ForbiddenOperationError):
        client.list_resources("products", display=["id"], limit=limit)


@pytest.mark.parametrize("value", ["1]&display=[full", "a|b", ""])
def test_filter_value_that_could_alter_the_query_is_refused(value: str) -> None:
    client = make_client(Recorder())

    with pytest.raises(ForbiddenOperationError):
        client.list_resources("products", display=["id"], filters={"id": [value]})


def test_http_error_carries_status_but_neither_body_nor_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=f"{BODY_MARKER} {KEY}")

    client = make_client(Recorder(handler))

    with pytest.raises(WebserviceHttpError) as error:
        client.get_api_root()

    assert error.value.status == 500
    assert BODY_MARKER not in str(error.value)
    assert KEY not in str(error.value)


def test_transport_error_carries_only_the_error_type() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"{BODY_MARKER} {request.url} {KEY}")

    client = make_client(Recorder(handler))

    with pytest.raises(WebserviceTransportError) as error:
        client.get_api_root()

    assert error.value.error_type == "ConnectError"
    assert BODY_MARKER not in str(error.value)
    assert KEY not in str(error.value)
    assert error.value.__suppress_context__


def test_redirect_is_not_followed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "https://elsewhere.invalid/"})

    recorder = Recorder(handler)
    client = make_client(recorder)

    with pytest.raises(WebserviceHttpError) as error:
        client.get_api_root()

    assert error.value.status == 302
    assert len(recorder.requests) == 1


def test_logs_contain_neither_key_nor_response_body(caplog: pytest.LogCaptureFixture) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/":
            return httpx.Response(200, text=ROOT_XML)
        return httpx.Response(200, json={"products": [{"name": BODY_MARKER}]})

    client = make_client(Recorder(handler))

    with caplog.at_level(logging.DEBUG):
        client.list_resources("products", display=["name"])

    assert caplog.records
    assert KEY not in caplog.text
    assert BODY_MARKER not in caplog.text
    assert "?" not in caplog.text


def test_repr_hides_the_key() -> None:
    client = make_client(Recorder())

    assert KEY not in repr(client)
    assert KEY not in repr(Secret(KEY))


def test_empty_result_is_an_empty_list() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/":
            return httpx.Response(200, text=ROOT_XML)
        return httpx.Response(200, text="[]")

    client = make_client(Recorder(handler))

    assert client.list_resources("products", display=["id"]) == []


def test_parallel_requests_never_exceed_the_limit() -> None:
    lock = threading.Lock()
    in_flight = 0
    peak = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, peak
        if request.url.path == "/api/":
            return httpx.Response(200, text=ROOT_XML)
        with lock:
            in_flight += 1
            peak = max(peak, in_flight)
        time.sleep(0.02)
        with lock:
            in_flight -= 1
        return httpx.Response(200, json={"products": []})

    client = make_client(Recorder(handler))
    client.exposed_resources()

    with ThreadPoolExecutor(max_workers=16) as pool:
        futures = [
            pool.submit(client.list_resources, "products", display=["id"]) for _ in range(32)
        ]
        for future in futures:
            future.result()

    assert 1 < peak <= API_MAX_PARALLEL_REQUESTS


@pytest.mark.parametrize("limit", [0, API_MAX_PARALLEL_REQUESTS + 1])
def test_parallel_limit_above_the_policy_is_refused(limit: int) -> None:
    with pytest.raises(ValueError, match="max_parallel_requests"):
        make_client(Recorder(), max_parallel_requests=limit)


COMBINATIONS_XML = (
    '<combinations get="true" put="false" post="false" patch="false" delete="false"/>'
)
COMBINATION_ROOT_XML = ROOT_XML.replace("<currencies", f"{COMBINATIONS_XML}\n<currencies")


def _combination_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/api/":
        return httpx.Response(200, text=COMBINATION_ROOT_XML)
    return httpx.Response(
        200,
        json={
            "combination": {
                "id": 9,
                "associations": {"product_option_values": [{"id": 1}]},
            }
        },
    )


def test_get_record_returns_the_combination_with_its_associations() -> None:
    recorder = Recorder(_combination_handler)
    client = make_client(recorder)

    record = client.get_record("combinations", 9)

    assert record["associations"]["product_option_values"] == [{"id": 1}]
    assert recorder.requests[-1].method == "GET"
    assert recorder.requests[-1].url.path == "/api/combinations/9"


@pytest.mark.parametrize("resource", ["products", "customers", "orders", "carriers", "../x"])
def test_get_record_refuses_every_resource_outside_its_allow_list(resource: str) -> None:
    recorder = Recorder(_combination_handler)
    client = make_client(recorder)

    with pytest.raises(ForbiddenOperationError):
        client.get_record(resource, 1)

    assert recorder.requests == []


@pytest.mark.parametrize("record_id", [0, -1])
def test_get_record_refuses_a_non_positive_id(record_id: int) -> None:
    recorder = Recorder(_combination_handler)
    client = make_client(recorder)

    with pytest.raises(ForbiddenOperationError):
        client.get_record("combinations", record_id)
