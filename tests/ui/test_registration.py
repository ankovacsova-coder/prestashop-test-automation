"""Controlled registration and sign-in to the new account (R-STATE-02, 4.6 row 7).

Runs only in the scheduled `scheduled_registration` job: other runs deselect it, and
`registration_enabled` stops it before navigation otherwise. It creates a persistent account, so
it has an area and a priority marker but no suite marker (4.4, R-STATE exception). Success is
verified through the UI and a fresh sign-in, never through the `customers` endpoint. It is never
retried after submission (R-STATE-05); recording is off (R-ART-01, sensitive marker).
"""

import allure
import pytest
from playwright.sync_api import Page, expect

from factories.customer_factory import RegistrationCustomer
from pages.login_page import LoginPage
from pages.registration_page import RegistrationPage

pytestmark = [pytest.mark.registration, pytest.mark.p2]


def test_new_customer_registers_with_birth_date_and_signs_in(
    registration_enabled: None, page: Page, registration_customer: RegistrationCustomer
) -> None:
    customer = registration_customer
    registration = RegistrationPage(page)

    with allure.step("Open the English registration form"):
        registration.open("en")
        expect(registration.form).to_be_visible()

    with allure.step("Fill registration-customer with an MM/DD/YYYY birth date"):
        registration.fill_form(customer)
        registration.accept_mandatory_consents()
        expect(registration.customer_privacy_checkbox).to_be_checked()
        expect(registration.psgdpr_checkbox).to_be_checked()
        expect(registration.partner_offers_checkbox).not_to_be_checked()
        expect(registration.newsletter_checkbox).not_to_be_checked()

    with allure.step("Submit once; the account state is uncertain from here on (R-STATE-05)"):
        registration.submit()
        expect(registration.header.sign_out_link).to_be_visible()

    with allure.step("Sign out"):
        registration.header.sign_out()
        expect(registration.header.sign_in_link).to_be_visible()

    with allure.step("Sign in again as registration-customer"):
        login = LoginPage(page)
        login.open("en")
        login.sign_in(customer.email, customer.password)
        expect(login.form).to_be_hidden()
        expect(login.header.sign_out_link).to_be_visible()
        expect(login.header.account_link).to_be_visible()
