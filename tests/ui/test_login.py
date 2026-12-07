"""Sign-in with the dedicated account (chapter 3 risk "Registration, sign-in...", nightly).

Runs in `nightly-ui`, which holds the `prestashop-dedicated-account` concurrency group
(R-PAR-03). The `login` marker routes the test to `sensitive_artifacts_disabled` (R-ART-01);
titles and steps use the alias `dedicated-customer`, never the email (R-ART-06). The test signs
out at the end and creates no state.
"""

import allure
import pytest
from playwright.sync_api import Page, expect

from fixtures.customer_fixtures import DedicatedCustomer
from pages.login_page import LoginPage

pytestmark = [pytest.mark.login, pytest.mark.p2, pytest.mark.regression]


def test_dedicated_customer_signs_in_and_out(
    page: Page, dedicated_customer: DedicatedCustomer
) -> None:
    login = LoginPage(page)

    with allure.step("Open the English sign-in form"):
        login.open("en")
        expect(login.form).to_be_visible()

    with allure.step("Sign in as dedicated-customer"):
        login.sign_in(dedicated_customer.email.reveal(), dedicated_customer.password.reveal())
        expect(login.form).to_be_hidden()
        expect(login.header.sign_out_link).to_be_visible()
        expect(login.header.account_link).to_be_visible()

    with allure.step("Sign out dedicated-customer"):
        login.header.sign_out()
        expect(login.header.sign_in_link).to_be_visible()
