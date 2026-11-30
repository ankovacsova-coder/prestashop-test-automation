"""Read-only PrestaShop Webservice client (4.2, R-API).

The only layer that talks to `/api/`. It sends GET requests only (R-API-01), passes the key only
in the `Authorization` header (R-API-02), uses only resources exposed by the root response
(R-API-03), restricts responses through `display`, `filter`, and `limit` (R-API-04), and never
keeps or logs request/response bodies or headers (R-ART-05). It contains no assertions.
"""

import logging
import re
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import httpx

from config.settings import API_MAX_LIMIT, API_MAX_PARALLEL_REQUESTS, API_TIMEOUT_S, Secret

logger = logging.getLogger(__name__)
# httpx logs full URLs including the query at INFO; only the endpoint may be logged (R-ART-05).
logging.getLogger("httpx").setLevel(logging.WARNING)

_NAME_PATTERN: Final = re.compile(r"^[a-z][a-z0-9_]*$")
_FIELD_PATTERN: Final = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_VALUE_PATTERN: Final = re.compile(r"^[\w.\- ]+$")

# Personal-data resources (R-API-04); reading them needs an explicit test purpose and approval.
RESTRICTED_RESOURCES: Final = frozenset(
    {"customers", "addresses", "orders", "carts", "guests", "customer_threads", "customer_messages"}
)
RESTRICTED_PREFIXES: Final = ("order_", "customer_")

# Single-record reads return all fields (associations are unavailable through `display`), so
# they are allowed only for resources without personal data and with an explicit purpose.
RECORD_RESOURCES: Final = frozenset({"combinations"})


class WebserviceError(Exception):
    """Base error; messages never contain response bodies, headers, or the key (R-ART-05)."""


class ForbiddenOperationError(WebserviceError):
    """A request was refused locally before it was sent."""


class WebserviceHttpError(WebserviceError):
    def __init__(self, method: str, endpoint: str, status: int) -> None:
        super().__init__(f"{method} /api/{endpoint} returned HTTP {status}")
        self.method = method
        self.endpoint = endpoint
        self.status = status


class WebserviceTransportError(WebserviceError):
    def __init__(self, method: str, endpoint: str, error_type: str) -> None:
        super().__init__(f"{method} /api/{endpoint} failed: {error_type}")
        self.method = method
        self.endpoint = endpoint
        self.error_type = error_type


class WebserviceResponseError(WebserviceError):
    """The response could not be parsed."""


@dataclass(frozen=True, slots=True)
class ResourcePermissions:
    get: bool
    put: bool
    post: bool
    patch: bool
    delete: bool

    @property
    def read_only(self) -> bool:
        return self.get and not (self.put or self.post or self.patch or self.delete)


def _is_restricted(resource: str) -> bool:
    return resource in RESTRICTED_RESOURCES or resource.startswith(RESTRICTED_PREFIXES)


class PrestaShopWebserviceClient:
    def __init__(
        self,
        api_url: str,
        api_key: Secret,
        *,
        transport: httpx.BaseTransport | None = None,
        max_parallel_requests: int = API_MAX_PARALLEL_REQUESTS,
    ) -> None:
        if not 1 <= max_parallel_requests <= API_MAX_PARALLEL_REQUESTS:
            raise ValueError(f"max_parallel_requests must be 1..{API_MAX_PARALLEL_REQUESTS}")
        self._slots = threading.BoundedSemaphore(max_parallel_requests)
        self._lock = threading.Lock()
        self._exposed: dict[str, ResourcePermissions] | None = None
        self._client = httpx.Client(
            base_url=api_url,
            auth=httpx.BasicAuth(api_key.reveal(), ""),
            timeout=API_TIMEOUT_S,
            follow_redirects=False,
            transport=transport,
        )

    def __repr__(self) -> str:
        return "PrestaShopWebserviceClient()"

    def close(self) -> None:
        self._client.close()

    def request(self, method: str, endpoint: str, params: Mapping[str, str] | None = None) -> bytes:
        """Single exit point to the network; anything but GET fails before a request is sent."""
        if method.upper() != "GET":
            raise ForbiddenOperationError(f"{method} is not allowed: the client is read-only")
        started = time.monotonic()
        with self._slots:
            try:
                response = self._client.request("GET", endpoint, params=params)
            except httpx.HTTPError as error:
                raise WebserviceTransportError("GET", endpoint, type(error).__name__) from None
        logger.debug(
            "GET /api/%s -> %s in %.0f ms",
            endpoint,
            response.status_code,
            (time.monotonic() - started) * 1000,
        )
        if response.status_code != httpx.codes.OK:
            raise WebserviceHttpError("GET", endpoint, response.status_code)
        return response.content

    def get_api_root(self) -> dict[str, ResourcePermissions]:
        """Return the resources exposed for the key with their permitted operations."""
        content = self.request("GET", "")
        try:
            root = ET.fromstring(content)
        except ET.ParseError:
            raise WebserviceResponseError("The /api/ root is not valid XML") from None
        api = root.find("api")
        if api is None:
            raise WebserviceResponseError("The /api/ root has no <api> element")
        return {
            child.tag: ResourcePermissions(
                **{op: child.get(op) == "true" for op in ("get", "put", "post", "patch", "delete")}
            )
            for child in api
        }

    def exposed_resources(self) -> dict[str, ResourcePermissions]:
        """Read `/api/` once, before the first resource request (4.2)."""
        with self._lock:
            if self._exposed is None:
                self._exposed = self.get_api_root()
            return dict(self._exposed)

    def _check_resource(self, resource: str) -> None:
        if not _NAME_PATTERN.fullmatch(resource):
            raise ForbiddenOperationError("Invalid resource name")
        if _is_restricted(resource):
            raise ForbiddenOperationError(
                f"Resource {resource} is restricted (R-API-04); approval is required"
            )
        permissions = self.exposed_resources().get(resource)
        if permissions is None or not permissions.get:
            raise ForbiddenOperationError(f"Resource {resource} is not exposed for GET (R-API-03)")

    def get_resource_schema(self, resource: str) -> ET.Element:
        """Return the `synopsis` schema of a resource as parsed XML."""
        self._check_resource(resource)
        content = self.request("GET", resource, {"schema": "synopsis"})
        try:
            return ET.fromstring(content)
        except ET.ParseError:
            raise WebserviceResponseError(f"The {resource} schema is not valid XML") from None

    def list_resources(
        self,
        resource: str,
        *,
        display: Sequence[str],
        filters: Mapping[str, Sequence[str | int]] | None = None,
        limit: int = API_MAX_LIMIT,
    ) -> list[dict[str, Any]]:
        """List records restricted by `display`, `filters` (OR within one field), and `limit`."""
        self._check_resource(resource)
        if not display or "full" in display:
            raise ForbiddenOperationError(
                "display must list explicit fields, never full (R-API-04)"
            )
        if not 1 <= limit <= API_MAX_LIMIT:
            raise ForbiddenOperationError(f"limit must be 1..{API_MAX_LIMIT} (R-API-04)")
        params = {
            "output_format": "JSON",
            "display": f"[{','.join(_field(name) for name in display)}]",
            "limit": str(limit),
        }
        for field, values in (filters or {}).items():
            if not values:
                raise ForbiddenOperationError(f"Filter {field} has no values")
            joined = "|".join(_value(value) for value in values)
            params[f"filter[{_field(field)}]"] = f"[{joined}]"
        content = self.request("GET", resource, params)
        try:
            payload = httpx.Response(200, content=content).json()
        except ValueError:
            raise WebserviceResponseError(f"The {resource} response is not valid JSON") from None
        records = payload.get(resource, []) if isinstance(payload, dict) else []
        if not isinstance(records, list):
            raise WebserviceResponseError(f"The {resource} response has an unexpected shape")
        return [record for record in records if isinstance(record, dict)]

    def get_record(self, resource: str, record_id: int) -> dict[str, Any]:
        """Read one record including its `associations`; only for `RECORD_RESOURCES`."""
        if resource not in RECORD_RESOURCES:
            raise ForbiddenOperationError(f"Single-record reads of {resource} are not allowed")
        self._check_resource(resource)
        if record_id < 1:
            raise ForbiddenOperationError("record_id must be a positive integer")
        content = self.request("GET", f"{resource}/{record_id}", {"output_format": "JSON"})
        try:
            payload = httpx.Response(200, content=content).json()
        except ValueError:
            raise WebserviceResponseError(f"The {resource} response is not valid JSON") from None
        record = payload.get(resource.removesuffix("s")) if isinstance(payload, dict) else None
        if not isinstance(record, dict):
            raise WebserviceResponseError(f"The {resource} response has an unexpected shape")
        return record


def _field(name: str) -> str:
    if not _FIELD_PATTERN.fullmatch(name):
        raise ForbiddenOperationError("Invalid field name")
    return name


def _value(value: str | int) -> str:
    text = str(value)
    if not _VALUE_PATTERN.fullmatch(text):
        raise ForbiddenOperationError("Invalid filter value")
    return text
