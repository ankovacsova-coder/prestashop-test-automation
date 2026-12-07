"""Registration form (4.2, R-STATE-02). Locators and actions only.

Only the mandatory consents can be ticked; there is deliberately no action for the optional
partner-offer (`optin`) and newsletter checkboxes. Locators are scoped to `#customer-form`
because the footer has its own newsletter email field.
"""

from playwright.sync_api import Locator, Page

from factories.customer_factory import RegistrationCustomer
from pages.components.header_component import HeaderComponent
from pages.locale import Locale

_FORM = "#customer-form"


class RegistrationPage:
    def __init__(self, page: Page) -> None:
        self._page = page
        self.header = HeaderComponent(page)

    def open(self, locale: Locale) -> None:
        self._page.goto(f"/{locale}/registration")

    @property
    def form(self) -> Locator:
        return self._page.locator(_FORM)

    def gender_option(self, gender_id: str) -> Locator:
        return self.form.locator(f'input[name="id_gender"][value="{gender_id}"]')

    @property
    def first_name_input(self) -> Locator:
        return self.form.locator('input[name="firstname"]')

    @property
    def last_name_input(self) -> Locator:
        return self.form.locator('input[name="lastname"]')

    @property
    def email_input(self) -> Locator:
        return self.form.locator('input[name="email"]')

    @property
    def password_input(self) -> Locator:
        return self.form.locator('input[name="password"]')

    @property
    def birth_date_input(self) -> Locator:
        return self.form.locator('input[name="birthday"]')

    @property
    def customer_privacy_checkbox(self) -> Locator:
        return self.form.locator('input[name="customer_privacy"]')

    @property
    def psgdpr_checkbox(self) -> Locator:
        return self.form.locator('input[name="psgdpr"]')

    @property
    def partner_offers_checkbox(self) -> Locator:
        return self.form.locator('input[name="optin"]')

    @property
    def newsletter_checkbox(self) -> Locator:
        return self.form.locator('input[name="newsletter"]')

    @property
    def submit_button(self) -> Locator:
        return self.form.locator('button[data-link-action="save-customer"]')

    def fill_form(self, customer: RegistrationCustomer) -> None:
        self.gender_option(customer.gender_id).check()
        self.first_name_input.fill(customer.first_name)
        self.last_name_input.fill(customer.last_name)
        self.email_input.fill(customer.email)
        self.password_input.fill(customer.password)
        self.birth_date_input.fill(customer.birth_date)

    def accept_mandatory_consents(self) -> None:
        self.customer_privacy_checkbox.check()
        self.psgdpr_checkbox.check()

    def submit(self) -> None:
        with self._page.expect_navigation():
            self.submit_button.click()
