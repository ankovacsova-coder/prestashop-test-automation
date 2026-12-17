"""Removal of secrets and personal data from text before it is written anywhere (R-ART-05/06).

`redact_text` is idempotent: redacting already redacted text changes nothing, which lets
`find_leaks` use every stage as a detector (fail-closed second check).
"""

import base64
import os
import re
from collections.abc import Callable, Iterable, Mapping

from config.settings import SECRET_VARIABLES

REDACTED = "[REDACTED]"
_MIN_SECRET_LENGTH = 4
_MIN_PERSONAL_LENGTH = 5

_personal_values: set[str] = set()


def register_personal_value(value: str) -> None:
    """Remember a generated personal value (email, address, postcode) so it is masked everywhere."""
    if len(value.strip()) >= _MIN_PERSONAL_LENGTH:
        _personal_values.add(value)


def clear_personal_values() -> None:
    _personal_values.clear()


def _b64(value: str) -> str:
    return base64.b64encode(value.encode()).decode()


def known_secret_values(environ: Mapping[str, str] | None = None) -> list[str]:
    """Secret values from the environment plus derived forms (Basic-auth encodings)."""
    env = os.environ if environ is None else environ
    values: list[str] = []
    for name in sorted(SECRET_VARIABLES):
        value = env.get(name, "").strip()
        if len(value) >= _MIN_SECRET_LENGTH:
            values.extend([value, _b64(value), _b64(f"{value}:"), _b64(f":{value}")])
    return values


def _all_values(secrets: Iterable[str] | None) -> list[str]:
    values = known_secret_values() if secrets is None else list(secrets)
    values.extend(_personal_values)
    return sorted({v for v in values if v}, key=len, reverse=True)


def strip_query(url: str) -> str:
    """URL without credentials, query string, and fragment."""
    return _CREDENTIALS.sub(r"\1", url.split("?", 1)[0].split("#", 1)[0])


_CREDENTIALS = re.compile(r"(\b[a-z][a-z0-9+.-]*://)[^\s/@\"'<>]+@", re.IGNORECASE)
_SCHEME_URL_QUERY = re.compile(
    r"(\b[a-z][a-z0-9+.-]*://[^\s\"'<>?#]*)[?#][^\s\"'<>]*", re.IGNORECASE
)
_PATH_QUERY = re.compile(r"(?<![\w/:])(/[\w.%~/-]+)\?[^\s\"'<>]+")
_HEADER = re.compile(
    r"(\"?'?\b(?:proxy-authorization|authorization|set-cookie|cookie|x-api-key)\"?'?\s*[:=]\s*+)"
    r"(?!\[REDACTED\])(?:\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\r\n]*)",
    re.IGNORECASE,
)
_SCHEME_TOKEN = re.compile(r"\b(bearer|basic)(\s+)([A-Za-z0-9._~+/=-]{6,})", re.IGNORECASE)
_KEY_VALUE = re.compile(
    r"(\w*token|password|passwd|pwd|secret|api[_-]?key|session[_-]?id|phpsessid|storage_state"
    r"|csrf\w*)(\"?'?\s*[:=]\s*+)(?!\[REDACTED\])(\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s&,;)}\]\"']+)",
    re.IGNORECASE,
)
_PERSONAL_JSON = re.compile(
    r"(\"(?:firstname|lastname|email|birthday|phone|phone_mobile|address1|address2|postcode|city"
    r"|company|vat_number|passwd)\"\s*:\s*+)(?!\[REDACTED\])(\"[^\"]*\"|[^\s,}\]]+)",
    re.IGNORECASE,
)
_INPUT_TAG = re.compile(r"<input\b[^>]*>", re.IGNORECASE)
_SECRET_INPUT_NAME = re.compile(
    r"(?:name|type)\s*=\s*[\"'][^\"']*(?:token|csrf|password)[^\"']*[\"']", re.IGNORECASE
)
_INPUT_VALUE = re.compile(r"(value\s*=\s*)([\"'])(?!\[REDACTED\])[^\"']*\2", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _redact_values(text: str, secrets: Iterable[str] | None) -> str:
    for value in _all_values(secrets):
        text = text.replace(value, REDACTED)
    return text


def _redact_urls(text: str, secrets: Iterable[str] | None) -> str:
    text = _CREDENTIALS.sub(r"\1", text)
    text = _SCHEME_URL_QUERY.sub(r"\1", text)
    return _PATH_QUERY.sub(r"\1", text)


def _redact_headers(text: str, secrets: Iterable[str] | None) -> str:
    return _HEADER.sub(lambda m: f"{m.group(1)}{REDACTED}", text)


def _redact_scheme_tokens(text: str, secrets: Iterable[str] | None) -> str:
    def replace(match: re.Match[str]) -> str:
        scheme, space, token = match.groups()
        if scheme.lower() == "basic" and not re.search(r"[\d=+/._~-]", token):
            return match.group(0)  # prose such as "basic information"
        return f"{scheme}{space}{REDACTED}"

    return _SCHEME_TOKEN.sub(replace, text)


def _redact_key_values(text: str, secrets: Iterable[str] | None) -> str:
    return _KEY_VALUE.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", text)


def _redact_personal_json(text: str, secrets: Iterable[str] | None) -> str:
    return _PERSONAL_JSON.sub(lambda m: f"{m.group(1)}{REDACTED}", text)


def _redact_inputs(text: str, secrets: Iterable[str] | None) -> str:
    def replace(match: re.Match[str]) -> str:
        tag = match.group(0)
        if not _SECRET_INPUT_NAME.search(tag):
            return tag
        return _INPUT_VALUE.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}{m.group(2)}", tag)

    return _INPUT_TAG.sub(replace, text)


def _redact_emails(text: str, secrets: Iterable[str] | None) -> str:
    return _EMAIL.sub(REDACTED, text)


_Stage = Callable[[str, Iterable[str] | None], str]
_STAGES: tuple[tuple[str, _Stage], ...] = (
    ("secret_value", _redact_values),
    ("url_query_or_credentials", _redact_urls),
    ("auth_or_cookie_header", _redact_headers),
    ("bearer_or_basic_token", _redact_scheme_tokens),
    ("token_or_password", _redact_key_values),
    ("personal_json_field", _redact_personal_json),
    ("secret_input_value", _redact_inputs),
    ("email", _redact_emails),
)


def redact_text(text: str, secrets: Iterable[str] | None = None) -> str:
    """Mask secrets, cookies, auth headers, tokens, emails, and query strings in free text.

    `secrets=None` uses the secret values from the environment; pass an explicit iterable
    in tests.
    """
    for _, stage in _STAGES:
        text = stage(text, secrets)
    return text


def find_leaks(text: str, secrets: Iterable[str] | None = None) -> list[str]:
    """Names of the leak kinds still present in `text`; empty means clean."""
    return [name for name, stage in _STAGES if stage(text, secrets) != text]


_UNSAFE_IDENTIFIER = re.compile(r"://|[?@]|\d{4,}|\d{3} \d{2}")


def unsafe_identifier(text: str, secrets: Iterable[str] | None = None) -> bool:
    """True when a test id could carry a URL, email, postcode, number, or known leak (R-ART-06)."""
    return bool(_UNSAFE_IDENTIFIER.search(text) or find_leaks(text, secrets))
