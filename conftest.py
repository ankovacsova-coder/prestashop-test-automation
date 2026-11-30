"""Root pytest configuration with base fixtures only (4.1)."""

from typing import Any

import pytest
from playwright.sync_api import BrowserContext, expect

from config import settings as cfg
from config.settings import ConfigurationError, Settings, load_env_file, load_settings

pytest_plugins = [
    "fixtures.api_fixtures",
    "fixtures.app_fixtures",
    "fixtures.cart_fixtures",
    "fixtures.checkout_fixtures",
    "fixtures.locale_fixtures",
]


def pytest_configure(config: pytest.Config) -> None:
    load_env_file()
    expect.set_options(timeout=cfg.EXPECT_TIMEOUT_MS)


@pytest.fixture(scope="session")
def settings() -> Settings:
    try:
        return load_settings()
    except ConfigurationError as error:
        pytest.exit(str(error), returncode=pytest.ExitCode.USAGE_ERROR)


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
def context(context: BrowserContext) -> BrowserContext:
    context.set_default_navigation_timeout(cfg.NAVIGATION_TIMEOUT_MS)
    return context
