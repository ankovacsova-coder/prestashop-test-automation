"""Customer fixtures (4.2): the registration guard and customer inputs.

Two layers protect the controlled registration exception (R-STATE-02, R-STATE-04):
1. collection: `registration` tests are deselected unless the run is exactly the scheduled
   `scheduled_registration` job, so no other run can even start them;
2. `registration_enabled`: re-checks every condition before the test navigates and fails the test
   visibly (never a skip) when one is unmet.
"""

import os
from collections.abc import Sequence
from dataclasses import dataclass

import pytest

from config.settings import (
    STANDARD_CUSTOMER_EMAIL_VAR,
    STANDARD_CUSTOMER_PASSWORD_VAR,
    ConfigurationError,
    Secret,
    require_secret,
)
from factories.customer_factory import CustomerFactory, RegistrationCustomer
from support.ids import current_run_id, utc_date
from support.state_guards import registration_problems

REGISTRATION_MARKER = "registration"


@dataclass(frozen=True, slots=True, repr=False)
class DedicatedCustomer:
    """The project's dedicated account (4.3); only the alias ever reaches output (R-ART-06)."""

    email: Secret
    password: Secret

    def __repr__(self) -> str:
        return "DedicatedCustomer(alias='dedicated-customer')"


def _problems(config: pytest.Config) -> list[str]:
    return registration_problems(
        os.environ,
        getattr(config.option, "markexpr", None),
        getattr(config.option, "numprocesses", None),
    )


def split_registration_items(
    items: Sequence[pytest.Item], allowed: bool
) -> tuple[list[pytest.Item], list[pytest.Item]]:
    """(kept, deselected): registration tests are kept only when the run is allowed."""
    kept: list[pytest.Item] = []
    deselected: list[pytest.Item] = []
    for item in items:
        if item.get_closest_marker(REGISTRATION_MARKER) is not None and not allowed:
            deselected.append(item)
        else:
            kept.append(item)
    return kept, deselected


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    kept, deselected = split_registration_items(items, allowed=not _problems(config))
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
