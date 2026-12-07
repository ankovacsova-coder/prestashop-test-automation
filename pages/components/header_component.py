"""Site header: product search, currency selector, and sign-in state (4.2)."""

import re

from playwright.sync_api import Locator, Page


class HeaderComponent:
    def __init__(self, page: Page) -> None:
        self._page = page

    @property
    def sign_in_link(self) -> Locator:
        return self._page.locator('.user-info a[href*="/login"]')

    @property
    def sign_out_link(self) -> Locator:
        return self._page.locator(".user-info a.logout")

    @property
    def account_link(self) -> Locator:
        return self._page.locator(".user-info a.account")

    def sign_out(self) -> None:
        with self._page.expect_navigation():
            self.sign_out_link.click()

    @property
    def search_input(self) -> Locator:
        return self._page.locator('#search_widget input[name="s"]')

    @property
    def selected_currency(self) -> Locator:
        return self._page.locator(".currency-selector button[data-toggle] span.expand-more")

    def currency_option(self, iso_code: str) -> Locator:
        return self._page.locator(".currency-selector ul.dropdown-menu a.dropdown-item").filter(
            has_text=iso_code
        )

    def search(self, term: str) -> None:
        self.search_input.fill(term)
        self.search_input.press("Enter")
        self._page.wait_for_url(re.compile(r"controller=search"))

    def select_currency(self, iso_code: str) -> None:
        self._page.locator(".currency-selector button[data-toggle]").click()
        with self._page.expect_navigation():
            self.currency_option(iso_code).click()
