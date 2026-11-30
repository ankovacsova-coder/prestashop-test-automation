"""Locale fixture (4.2): a clean per-test browser context with an explicit locale (R-PAR-01)."""

from dataclasses import dataclass

import pytest
from playwright.sync_api import Page

from pages.home_page import HomePage
from pages.locale import Locale


@dataclass(frozen=True, slots=True)
class LocaleSession:
    code: Locale
    home: HomePage


@pytest.fixture
def locale(request: pytest.FixtureRequest, page: Page) -> LocaleSession:
    """Parametrise indirectly: `@pytest.mark.parametrize("locale", ["en", "cs"], indirect=True)`.

    The `page` fixture builds a new context per test, so nothing is inherited from earlier runs.
    """
    code: Locale = request.param
    home = HomePage(page)
    home.open(code)
    return LocaleSession(code=code, home=home)
