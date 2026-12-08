"""Non-sensitive settings and lazy access to required environment variables (4.3, 4.7).

Required variables are checked lazily: `TEST_ENV` when settings are first loaded, each secret
only when it is first required. Unit tests and `pytest --collect-only` need no variables (5.1).
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Final

from dotenv import load_dotenv

from config.environments import Environment, UnknownEnvironmentError, get_environment

PROJECT_ROOT: Final = Path(__file__).resolve().parent.parent
DOTENV_PATH: Final = PROJECT_ROOT / ".env"

TEST_ENV_VAR: Final = "TEST_ENV"
PRESTASHOP_READ_API_KEY_VAR: Final = "PRESTASHOP_READ_API_KEY"
STANDARD_CUSTOMER_EMAIL_VAR: Final = "STANDARD_CUSTOMER_EMAIL"
STANDARD_CUSTOMER_PASSWORD_VAR: Final = "STANDARD_CUSTOMER_PASSWORD"
SECRET_VARIABLES: Final = frozenset(
    {
        PRESTASHOP_READ_API_KEY_VAR,
        STANDARD_CUSTOMER_EMAIL_VAR,
        STANDARD_CUSTOMER_PASSWORD_VAR,
    }
)

# Timeouts (4.7, R-PAR-05). The single-test timeout is also set in pytest.ini.
EXPECT_TIMEOUT_MS: Final = 10_000
NAVIGATION_TIMEOUT_MS: Final = 30_000
TEST_TIMEOUT_S: Final = 120
JOB_TIMEOUT_MINUTES: Final[Mapping[str, int]] = MappingProxyType(
    {
        "test_code_checks": 10,
        "pr_smoke": 15,
        "nightly": 45,
        "pre_submission": 30,
        "scheduled_registration": 15,
    }
)
# Jobs that 4.7 does not size; Stage 6 choices, kept separate from the 4.7 values above.
CI_ONLY_JOB_TIMEOUT_MINUTES: Final[Mapping[str, int]] = MappingProxyType(
    {"quarantine": 15, "diagnostic": 30, "publish_dashboard": 10, "order_confirmation": 15}
)

# Browser (4.7)
DEFAULT_BROWSER: Final = "chromium"
VIEWPORT_WIDTH: Final = 1280
VIEWPORT_HEIGHT: Final = 720

# Load on the shared instance (4.7, R-PAR-02)
API_MAX_PARALLEL_REQUESTS: Final = 4
API_TIMEOUT_S: Final = 30
API_MAX_LIMIT: Final = 100

# Recording artifacts are globally off (R-ART-01); only dedicated fixtures may enable them.
RECORDING_ARTIFACTS_ENABLED: Final = False

# Artifact policy (6.4). The suite key must be a key of `config.reporting_policy.POLICIES`
# (R-REP-01); when it is unset or unknown, no failure artifacts are kept.
TEST_SUITE_VAR: Final = "TEST_SUITE"
SENSITIVE_MARKERS: Final = frozenset(
    {"login", "registration", "account", "checkout", "order_confirmation"}
)
NON_SENSITIVE_MARKERS: Final = frozenset({"catalog", "cart"})
TEST_RESULTS_DIR: Final = "test-results"
ALLURE_RESULTS_DIR: Final = "allure-results"
ALLURE_DASHBOARD_DIR: Final = "allure-dashboard-results"
RUN_METADATA_FILE: Final = "run-metadata.json"
FAILURE_ARTIFACTS_SUBDIR: Final = "artifacts"
# Never kept anywhere in run outputs (R-ART-04, R-ART-07): trace archives, HAR, storage state.
FORBIDDEN_ARTIFACT_PATTERNS: Final = (
    "*.zip",
    "*.har",
    "*.trace",
    "*trace*",
    "*storage_state*",
    "*.network",
)

# Registration email: ps-reg-<UTC date>-<run_id>@example.com (R-STATE-02)
REGISTRATION_EMAIL_DOMAIN: Final = "example.com"
REGISTRATION_EMAIL_PREFIX: Final = "ps-reg"

# Controlled registration exception (R-STATE-02, R-STATE-04). The workflow mirrors the concurrency
# group into REGISTRATION_LOCK because GitHub does not expose the group at runtime.
REGISTRATION_SUITE: Final = "scheduled_registration"
REGISTRATION_JOB: Final = "scheduled_registration"
REGISTRATION_CRON: Final = "0 6 * * 1"
REGISTRATION_MARKER_EXPRESSION: Final = "registration"
REGISTRATION_LOCK_VAR: Final = "REGISTRATION_LOCK"
REGISTRATION_LOCK_GROUP: Final = "prestashop-registration"
NIGHTLY_CRON: Final = "0 1 * * *"

# Order confirmation (R-STATE-03, R-STATE-04, R-PAR-03): only a manual pre_submission dispatch
# with confirm_order=true, in its own job under the dedicated-account lock (mirrored like the
# registration lock). Reported under the pre_submission policy key (4.4, 6.2).
ORDER_CONFIRMATION_SUITE: Final = "pre_submission"
ORDER_CONFIRMATION_JOB: Final = "order_confirmation"
ORDER_CONFIRMATION_MARKER_EXPRESSION: Final = "order_confirmation"
ORDER_CONFIRMATION_INPUT: Final = "confirm_order"
ORDER_CONFIRMATION_LOCK_VAR: Final = "ORDER_CONFIRMATION_LOCK"
DEDICATED_ACCOUNT_LOCK_GROUP: Final = "prestashop-dedicated-account"

# Guest checkout email: ps-guest-<UTC date>-<run_id>-<n>@example.com. A guest record cannot sign in
# and is an accepted side effect of guest checkout, not an account (R-STATE-01).
GUEST_EMAIL_DOMAIN: Final = "example.com"
GUEST_EMAIL_PREFIX: Final = "ps-guest"

# Generated identifiers that are redacted in-process and must never appear in any run output or
# published file (R-ART-06, R-ART-09).
GENERATED_IDENTIFIER_PREFIXES: Final = (f"{REGISTRATION_EMAIL_PREFIX}-", f"{GUEST_EMAIL_PREFIX}-")
# Fragments of the order-confirmation URL, whose query string carries the order id and key; they
# must never appear in any run output or published file (R-STATE-05, R-ART-06, R-ART-09).
CONFIRMATION_URL_FRAGMENTS: Final = ("id_order=", "order-confirmation?")


class ConfigurationError(Exception):
    def __init__(self, variable: str, message: str) -> None:
        super().__init__(message)
        self.variable = variable


class Secret:
    """Holds a secret value that is never shown by repr/str (R-ART-06)."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Secret('[REDACTED]')"

    def __str__(self) -> str:
        return "[REDACTED]"


@dataclass(frozen=True, slots=True)
class Settings:
    environment: Environment

    @property
    def base_url(self) -> str:
        return self.environment.base_url

    @property
    def api_url(self) -> str:
        return self.environment.api_url


def load_env_file(path: Path = DOTENV_PATH) -> None:
    """Load a local `.env`; real environment variables take precedence (4.7)."""
    load_dotenv(dotenv_path=path, override=False)


def _require(name: str, environ: Mapping[str, str]) -> str:
    value = environ.get(name, "")
    if not value.strip():
        raise ConfigurationError(
            name,
            f"Required environment variable {name} is not set. "
            "Set it in the local .env file (see .env.example) or as a CI secret.",
        )
    return value


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if environ is None else environ
    name = _require(TEST_ENV_VAR, env).strip()
    try:
        environment = get_environment(name)
    except UnknownEnvironmentError as error:
        raise ConfigurationError(TEST_ENV_VAR, f"{TEST_ENV_VAR}: {error}") from None
    return Settings(environment=environment)


def require_secret(name: str, environ: Mapping[str, str] | None = None) -> Secret:
    if name not in SECRET_VARIABLES:
        raise ValueError(f"{name} is not a known secret variable")
    env = os.environ if environ is None else environ
    return Secret(_require(name, env))
