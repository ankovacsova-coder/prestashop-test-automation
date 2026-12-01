"""Secrets, cookies, headers and personal data are removed from text (R-ART-05/06)."""

import base64
from collections.abc import Iterator

import pytest

from support.redaction import (
    REDACTED,
    clear_personal_values,
    find_leaks,
    redact_text,
    register_personal_value,
    strip_query,
)

FAKE_KEY = "FAKEKEY0123456789ABCDEF"
SECRETS = [FAKE_KEY]


@pytest.fixture(autouse=True)
def _clean_personal_values() -> Iterator[None]:
    clear_personal_values()
    yield
    clear_personal_values()


def test_secret_value_is_removed() -> None:
    assert FAKE_KEY not in redact_text(f"key={FAKE_KEY} used", SECRETS)


def test_basic_auth_header_and_its_encoding_are_removed() -> None:
    encoded = base64.b64encode(f"{FAKE_KEY}:".encode()).decode()
    text = redact_text(f"Authorization: Basic {encoded}", SECRETS)
    assert encoded not in text


def test_bearer_token_is_removed() -> None:
    assert "abc.def.ghi" not in redact_text("Authorization: Bearer abc.def.ghi", [])


def test_cookie_headers_are_removed() -> None:
    text = redact_text("Cookie: PrestaShop-a1b2=SESSIONVALUE123; x=y\nSet-Cookie: id=ZZZ999", [])
    assert "SESSIONVALUE123" not in text
    assert "ZZZ999" not in text


def test_email_is_removed() -> None:
    assert "jan.novak@example.com" not in redact_text("mail jan.novak@example.com sent", [])


def test_url_query_and_credentials_are_removed() -> None:
    text = redact_text("GET https://user:pw123@shop.test/cs/cart?token=abc&id=5#frag", [])
    assert "pw123" not in text
    assert "token=abc" not in text
    assert "frag" not in text


def test_strip_query() -> None:
    assert strip_query("https://shop.test/en/search?s=abc#x") == "https://shop.test/en/search"


def test_registered_personal_values_are_removed() -> None:
    register_personal_value("Testovaci 1")
    assert "Testovaci 1" not in redact_text("ship to Testovaci 1, Praha", [])


@pytest.mark.parametrize(
    "snippet",
    [
        'var prestashop = {"static_token":"0123456789abcdef0123456789abcdef","x":1};',
        '<input type="hidden" name="token" value="0123456789abcdef0123456789abcdef">',
        "static_token: '0123456789abcdef0123456789abcdef'",
        "password=TopSecret99",
        '{"email": "a.b@c.cz", "passwd": "TopSecret99"}',
    ],
)
def test_page_tokens_and_inputs_are_removed(snippet: str) -> None:
    text = redact_text(snippet, [])
    assert "0123456789abcdef0123456789abcdef" not in text
    assert "TopSecret99" not in text
    assert "a.b@c.cz" not in text


def test_redaction_is_idempotent() -> None:
    once = redact_text(f"Cookie: a=b\nuser x@y.cz key {FAKE_KEY}", SECRETS)
    assert redact_text(once, SECRETS) == once
    assert REDACTED in once


def test_find_leaks_detects_and_clean_text_passes() -> None:
    assert find_leaks("password=Hunter2xx", [])
    assert find_leaks("contact x@y.cz", [])
    assert find_leaks("plain text about carts", []) == []


def test_find_leaks_accepts_redacted_output() -> None:
    raw = f"Cookie: a=b\nuser x@y.cz key {FAKE_KEY} https://s.test/?q=1"
    assert find_leaks(redact_text(raw, SECRETS), SECRETS) == []
