"""Network and console log filtering (R-ART-05).

Only method, endpoint without query string, HTTP status, timing, and a coarse error type are
kept. Headers, cookies, and request/response bodies are never read.
"""

import re
from dataclasses import dataclass
from typing import Final, Protocol

from support.redaction import redact_text, strip_query

_ERROR_TYPE: Final = re.compile(r"net::(ERR_[A-Z0-9_]+)")
_MAX_CONSOLE_TEXT: Final = 500


class RequestLike(Protocol):
    @property
    def method(self) -> str: ...

    @property
    def url(self) -> str: ...


@dataclass(frozen=True, slots=True)
class NetworkEntry:
    method: str
    endpoint: str
    status: int | None
    timing_ms: int | None
    error_type: str | None

    def as_dict(self) -> dict[str, str | int | None]:
        return {
            "method": self.method,
            "endpoint": self.endpoint,
            "status": self.status,
            "timing_ms": self.timing_ms,
            "error_type": self.error_type,
        }


def error_type(failure: str | None) -> str | None:
    """Coarse error type such as `ERR_CONNECTION_RESET`; the failure text itself is dropped."""
    if not failure:
        return None
    match = _ERROR_TYPE.search(failure)
    return match.group(1) if match else "unknown"


def network_entry(
    request: RequestLike,
    status: int | None = None,
    timing_ms: float | None = None,
    failure: str | None = None,
) -> NetworkEntry:
    return NetworkEntry(
        method=request.method.upper(),
        endpoint=redact_text(strip_query(request.url)),
        status=status,
        timing_ms=None if timing_ms is None or timing_ms < 0 else round(timing_ms),
        error_type=error_type(failure),
    )


def console_entry(kind: str, text: str, location_url: str = "") -> dict[str, str]:
    """Console message with redacted, truncated text and a location without query string."""
    return {
        "type": kind,
        "text": redact_text(text)[:_MAX_CONSOLE_TEXT],
        "location": redact_text(strip_query(location_url)),
    }
