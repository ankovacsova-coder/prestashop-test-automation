"""Root pytest configuration with base fixtures only (4.1)."""

import os
from typing import Any

import pytest
from playwright.sync_api import Browser, BrowserContext, expect

from config import settings as cfg
from config.settings import ConfigurationError, Settings, load_env_file, load_settings

pytest_plugins = [
    "support.reporting_hooks",
    "fixtures.api_fixtures",
    "fixtures.app_fixtures",
    "fixtures.artifact_fixtures",
    "fixtures.cart_fixtures",
    "fixtures.checkout_fixtures",
    "fixtures.customer_fixtures",
    "fixtures.locale_fixtures",
]


def pytest_configure(config: pytest.Config) -> None:
    load_env_file()
    expect.set_options(timeout=cfg.EXPECT_TIMEOUT_MS)


@pytest.fixture(autouse=True)
def _isolate_unit_tests_from_ci_environment(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unit tests must never write to the real job summary or outputs (GITHUB_* variables)."""
    if "unit" not in request.path.parts:
        return
    for name in [n for n in os.environ if n.startswith("GITHUB_")]:
        monkeypatch.delenv(name)


@pytest.fixture(scope="session")
def settings() -> Settings:
    try:
        return load_settings()
    except ConfigurationError as error:
        pytest.exit(str(error), returncode=pytest.ExitCode.USAGE_ERROR)


@pytest.fixture(scope="session")
def base_url(settings: Settings) -> str:
    """Overrides pytest-playwright's fallback fixture, which triggers PytestRemovedIn10Warning."""
    return settings.base_url


@pytest.fixture(scope="session")
def browser_context_args(
    browser_context_args: dict[str, Any], settings: Settings
) -> dict[str, Any]:
    return {
        **browser_context_args,
        "base_url": settings.base_url,
        "viewport": {"width": cfg.VIEWPORT_WIDTH, "height": cfg.VIEWPORT_HEIGHT},
    }


@pytest.fixture
def context(request: pytest.FixtureRequest, browser: Browser, browser_name: str) -> BrowserContext:
    """The context required by the test markers (R-ART-01, R-ART-03), created before navigation."""
    # Imported here so pytest can still assertion-rewrite these plugin modules.
    from fixtures.artifact_fixtures import create_context
    from support.reporting_hooks import BROWSER_KEY

    context = create_context(request)
    request.config.stash[BROWSER_KEY] = (browser_name, browser.version)
    context.set_default_navigation_timeout(cfg.NAVIGATION_TIMEOUT_MS)
    return context
