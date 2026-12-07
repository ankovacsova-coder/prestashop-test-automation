"""Customer fixtures (4.2): the state-changing guards, customer inputs, and the signed-in customer.

Two layers protect each controlled state-changing exception (R-STATE-02 to R-STATE-04):
1. collection: `registration` / `order_confirmation` tests are deselected unless the run is
   exactly their dedicated job, so no other run can even start them;
2. `registration_enabled` / `order_confirmation_enabled`: re-check every condition before the test
   navigates and fail the test visibly (never a skip) when one is unmet.

`logged_in_customer` signs in the dedicated account (R-PAR-03) through the UI inside the sensitive
browser context. Deviation from 4.2: no storage_state is created or reused; with a single signed-in
test it saves nothing and would weaken the R-ART storage-state guard.
"""

import os
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass

import allure
import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

from config.settings import (
    STANDARD_CUSTOMER_EMAIL_VAR,
    STANDARD_CUSTOMER_PASSWORD_VAR,
    ConfigurationError,
    Secret,
    require_secret,
)
from factories.customer_factory import CustomerFactory, RegistrationCustomer
from pages.cart_page import CartPage
from pages.login_page import LoginPage
from support.ids import current_run_id, utc_date
from support.state_guards import order_confirmation_problems, registration_problems

REGISTRATION_MARKER = "registration"
ORDER_CONFIRMATION_MARKER = "order_confirmation"
DEDICATED_CUSTOMER_ALIAS = "dedicated-customer"

_Guard = Callable[[Mapping[str, str], str | None, object], list[str]]


@dataclass(frozen=True, slots=True, repr=False)
class DedicatedCustomer:
    """The project's dedicated account (4.3); only the alias ever reaches output (R-ART-06)."""

    email: Secret
    password: Secret

    def __repr__(self) -> str:
        return f"DedicatedCustomer(alias='{DEDICATED_CUSTOMER_ALIAS}')"


def _problems(config: pytest.Config, guard: _Guard = registration_problems) -> list[str]:
    return guard(
        os.environ,
        getattr(config.option, "markexpr", None),
        getattr(config.option, "numprocesses", None),
    )


def split_guarded_items(
    items: Sequence[pytest.Item], marker: str, allowed: bool
) -> tuple[list[pytest.Item], list[pytest.Item]]:
    """(kept, deselected): tests with `marker` are kept only when the run is allowed."""
    kept: list[pytest.Item] = []
    deselected: list[pytest.Item] = []
    for item in items:
        if item.get_closest_marker(marker) is not None and not allowed:
            deselected.append(item)
        else:
            kept.append(item)
    return kept, deselected


def split_registration_items(
    items: Sequence[pytest.Item], allowed: bool
) -> tuple[list[pytest.Item], list[pytest.Item]]:
    return split_guarded_items(items, REGISTRATION_MARKER, allowed)


def split_order_confirmation_items(
    items: Sequence[pytest.Item], allowed: bool
) -> tuple[list[pytest.Item], list[pytest.Item]]:
    return split_guarded_items(items, ORDER_CONFIRMATION_MARKER, allowed)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    kept, deselected = split_registration_items(items, allowed=not _problems(config))
    kept, order_deselected = split_order_confirmation_items(
        kept, allowed=not _problems(config, order_confirmation_problems)
    )
    deselected += order_deselected
    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = kept


@pytest.fixture
def registration_enabled(request: pytest.FixtureRequest) -> None:
    """Stops the test before any navigation unless R-STATE-02/R-STATE-04 hold (4.2)."""
    problems = _problems(request.config)
    if problems:
        pytest.fail(
            "Registration is allowed only in the scheduled scheduled_registration job "
            f"(R-STATE-02, R-STATE-04): {'; '.join(problems)}",
            pytrace=False,
        )


@pytest.fixture
def registration_customer(registration_enabled: None) -> RegistrationCustomer:
    return CustomerFactory(run_id=current_run_id(), utc_date=utc_date()).create()


@pytest.fixture
def dedicated_customer() -> DedicatedCustomer:
    """Credentials from secrets only, read lazily when a test first needs them (4.3)."""
    try:
        return DedicatedCustomer(
            email=require_secret(STANDARD_CUSTOMER_EMAIL_VAR),
            password=require_secret(STANDARD_CUSTOMER_PASSWORD_VAR),
        )
    except ConfigurationError as error:
        pytest.fail(str(error), pytrace=False)


@pytest.fixture
def order_confirmation_enabled(request: pytest.FixtureRequest) -> None:
    """Stops the test before any navigation unless R-STATE-03/R-STATE-04/R-PAR-03 hold (4.2)."""
    problems = _problems(request.config, order_confirmation_problems)
    if problems:
        pytest.fail(
            "Order confirmation is allowed only in the order_confirmation job of a pre_submission "
            f"dispatch with confirm_order=true (R-STATE-03, R-STATE-04): {'; '.join(problems)}",
            pytrace=False,
        )


def _empty_cart(page: Page) -> None:
    cart = CartPage(page)
    cart.open("en")
    cart.remove_all()


@pytest.fixture
def logged_in_customer(page: Page, dedicated_customer: DedicatedCustomer) -> Iterator[str]:
    """Dedicated account signed in through the UI with an empty server-side cart (R-PAR-03).

    Yields only the alias. The cart is emptied through the UI before and after the test, also
    after a failure. Failure messages are fixed and never contain the email or page content.
    """
    signed_in = False
    with allure.step(f"Sign in as {DEDICATED_CUSTOMER_ALIAS}"):
        login = LoginPage(page)
        try:
            login.open("en")
            login.sign_in(dedicated_customer.email.reveal(), dedicated_customer.password.reveal())
            login.header.sign_out_link.wait_for(state="visible")
            signed_in = True
        except PlaywrightError:
            pass
    if not signed_in:
        pytest.fail(f"Sign-in as {DEDICATED_CUSTOMER_ALIAS} failed", pytrace=False)
    with allure.step(f"Empty the cart of {DEDICATED_CUSTOMER_ALIAS}"):
        _empty_cart(page)
    try:
        yield DEDICATED_CUSTOMER_ALIAS
    finally:
        with allure.step(f"Empty the cart of {DEDICATED_CUSTOMER_ALIAS}"):
            _empty_cart(page)
