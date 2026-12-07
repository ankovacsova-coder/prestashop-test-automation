"""Sign-in form (4.2). Locators and actions only; credentials are passed in, never stored."""

from playwright.sync_api import Locator, Page

from pages.components.header_component import HeaderComponent
from pages.locale import Locale

_FORM = "#login-form"


class LoginPage:
    def __init__(self, page: Page) -> None:
        self._page = page
        self.header = HeaderComponent(page)

    def open(self, locale: Locale) -> None:
        self._page.goto(f"/{locale}/login")

    @property
    def form(self) -> Locator:
        return self._page.locator(_FORM)

    @property
    def email_input(self) -> Locator:
        return self.form.locator('input[name="email"]')

    @property
    def password_input(self) -> Locator:
        return self.form.locator('input[name="password"]')

    @property
    def submit_button(self) -> Locator:
        return self.form.locator("button#submit-login")

    def sign_in(self, email: str, password: str) -> None:
        self.email_input.fill(email)
        self.password_input.fill(password)
        with self._page.expect_navigation():
            self.submit_button.click()
