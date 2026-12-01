"""Network and console logs keep only filtered fields (R-ART-05)."""

from dataclasses import dataclass

from support.network_log import console_entry, error_type, network_entry


@dataclass
class FakeRequest:
    method: str
    url: str
    headers: dict[str, str]


def test_entry_has_no_query_headers_or_bodies() -> None:
    request = FakeRequest(
        "post",
        "https://shop.test/en/cart?token=SECRETTOKEN&id=1",
        {"Cookie": "sid=COOKIEVALUE", "Authorization": "Basic QUJD"},
    )
    entry = network_entry(request, status=200, timing_ms=12.6)
    dumped = str(entry.as_dict())
    assert entry.method == "POST"
    assert entry.endpoint == "https://shop.test/en/cart"
    assert entry.status == 200
    assert entry.timing_ms == 13
    for forbidden in ("SECRETTOKEN", "COOKIEVALUE", "Basic", "Cookie"):
        assert forbidden not in dumped


def test_error_type_drops_failure_text() -> None:
    assert error_type("net::ERR_CONNECTION_RESET at https://x?a=b") == "ERR_CONNECTION_RESET"
    assert error_type("weird failure with secret") == "unknown"
    assert error_type(None) is None


def test_console_entry_is_redacted_and_truncated() -> None:
    entry = console_entry("error", "token=abcdef12345 " + "x" * 2000, "https://s.test/a?b=c")
    assert "abcdef12345" not in entry["text"]
    assert len(entry["text"]) <= 500
    assert entry["location"] == "https://s.test/a"
