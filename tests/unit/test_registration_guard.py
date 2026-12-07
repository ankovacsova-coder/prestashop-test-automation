"""Registration guard (R-STATE-02, R-STATE-04, strategy 4.2) and its collection layer."""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from config.settings import PROJECT_ROOT
from fixtures.customer_fixtures import DedicatedCustomer, split_registration_items
from support.state_guards import registration_problems, scheduled_cron


def _event(tmp_path: Path, payload: dict[str, Any]) -> str:
    path = tmp_path / "event.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return str(path)


def _allowed_env(tmp_path: Path) -> dict[str, str]:
    return {
        "GITHUB_ACTIONS": "true",
        "GITHUB_EVENT_NAME": "schedule",
        "GITHUB_EVENT_PATH": _event(tmp_path, {"schedule": "0 6 * * 1"}),
        "GITHUB_JOB": "scheduled_registration",
        "TEST_SUITE": "scheduled_registration",
        "REGISTRATION_LOCK": "prestashop-registration",
    }


def test_all_conditions_met_allows_registration(tmp_path: Path) -> None:
    assert registration_problems(_allowed_env(tmp_path), "registration", None) == []
    assert registration_problems(_allowed_env(tmp_path), " registration ", 0) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"GITHUB_ACTIONS": ""}, "GitHub Actions"),
        ({"GITHUB_EVENT_NAME": "workflow_dispatch"}, "trigger is not schedule"),
        ({"GITHUB_EVENT_NAME": "pull_request"}, "trigger is not schedule"),
        ({"GITHUB_JOB": "nightly-ui"}, "job is not scheduled_registration"),
        ({"TEST_SUITE": "nightly"}, "TEST_SUITE is not scheduled_registration"),
        ({"REGISTRATION_LOCK": ""}, "REGISTRATION_LOCK is not prestashop-registration"),
        ({"REGISTRATION_LOCK": "prestashop-dedicated-account"}, "REGISTRATION_LOCK"),
        ({"PYTEST_XDIST_WORKER": "gw0"}, "more than one worker"),
        ({"GITHUB_EVENT_PATH": ""}, "schedule is not '0 6 * * 1'"),
    ],
)
def test_each_unmet_condition_is_reported(
    tmp_path: Path, change: dict[str, str], expected: str
) -> None:
    env = {**_allowed_env(tmp_path), **change}
    problems = registration_problems(env, "registration", None)
    assert len(problems) == 1
    assert expected in problems[0]


def test_nightly_cron_is_refused(tmp_path: Path) -> None:
    env = {
        **_allowed_env(tmp_path),
        "GITHUB_EVENT_PATH": _event(tmp_path, {"schedule": "0 1 * * *"}),
    }
    assert registration_problems(env, "registration", None) == ["schedule is not '0 6 * * 1'"]


@pytest.mark.parametrize(
    "markexpr", [None, "", "registration or smoke", "not quarantine", "registration and p2"]
)
def test_marker_expression_must_be_exactly_registration(
    tmp_path: Path, markexpr: str | None
) -> None:
    problems = registration_problems(_allowed_env(tmp_path), markexpr, None)
    assert problems == ["marker expression is not exactly 'registration'"]


@pytest.mark.parametrize("numprocesses", [1, 4])
def test_xdist_workers_are_refused(tmp_path: Path, numprocesses: int) -> None:
    problems = registration_problems(_allowed_env(tmp_path), "registration", numprocesses)
    assert problems == ["more than one worker (pytest-xdist is active)"]


def test_local_run_reports_every_condition_without_values() -> None:
    problems = registration_problems({"STANDARD_CUSTOMER_EMAIL": "x@example.com"}, "", None)
    assert len(problems) == 7
    assert all("x@example.com" not in problem for problem in problems)


@pytest.mark.parametrize("content", ["not json", "[]", '{"schedule": 5}'])
def test_unreadable_event_payload_has_no_cron(tmp_path: Path, content: str) -> None:
    path = tmp_path / "event.json"
    path.write_text(content, encoding="utf-8")
    assert scheduled_cron({"GITHUB_EVENT_PATH": str(path)}) is None
    assert scheduled_cron({"GITHUB_EVENT_PATH": str(tmp_path / "missing.json")}) is None


# --- collection layer --------------------------------------------------------------------------


class _Item:
    def __init__(self, *markers: str) -> None:
        self._markers = set(markers)

    def get_closest_marker(self, name: str) -> object | None:
        return SimpleNamespace(name=name) if name in self._markers else None


def test_registration_items_are_deselected_unless_allowed() -> None:
    registration, login, cart = _Item("registration", "p2"), _Item("login"), _Item("cart")
    items: Any = [registration, login, cart]
    kept: Any
    dropped: Any
    kept, dropped = split_registration_items(items, allowed=False)
    assert (kept, dropped) == ([login, cart], [registration])
    kept, dropped = split_registration_items(items, allowed=True)
    assert (kept, dropped) == ([registration, login, cart], [])


# --- tests under the guard ---------------------------------------------------------------------

REGISTRATION_TEST = PROJECT_ROOT / "tests" / "ui" / "test_registration.py"
LOGIN_TEST = PROJECT_ROOT / "tests" / "ui" / "test_login.py"


def test_registration_test_uses_the_guard_and_has_no_suite_marker() -> None:
    text = REGISTRATION_TEST.read_text(encoding="utf-8")
    assert "pytestmark = [pytest.mark.registration, pytest.mark.p2]" in text
    for suite_marker in ("smoke", "regression", "quarantine"):
        assert f"pytest.mark.{suite_marker}" not in text
    assert "registration_enabled: None" in text


def test_login_test_markers_and_alias() -> None:
    text = LOGIN_TEST.read_text(encoding="utf-8")
    assert "pytestmark = [pytest.mark.login, pytest.mark.p2, pytest.mark.regression]" in text
    assert "dedicated-customer" in text
    assert "registration" not in text.split('"""', 2)[2]


@pytest.mark.parametrize(
    "path",
    [
        REGISTRATION_TEST,
        LOGIN_TEST,
        PROJECT_ROOT / "pages" / "registration_page.py",
        PROJECT_ROOT / "pages" / "login_page.py",
        PROJECT_ROOT / "factories" / "customer_factory.py",
        PROJECT_ROOT / "fixtures" / "customer_fixtures.py",
    ],
    ids=lambda p: p.name,
)
def test_registration_and_sign_in_never_use_the_webservice(path: Path) -> None:
    # Success is verified through the UI only, never the customers endpoint (R-STATE-02, R-API).
    text = path.read_text(encoding="utf-8")
    for forbidden in ("/api/", "webservice", "PrestaShopWebserviceClient", "api_get"):
        assert forbidden.lower() not in text.lower()


def test_registration_page_has_no_action_for_optional_offers() -> None:
    text = (PROJECT_ROOT / "pages" / "registration_page.py").read_text(encoding="utf-8")
    actions = text.split("def fill_form", 1)[1]
    assert "partner_offers_checkbox" not in actions
    assert "newsletter_checkbox" not in actions


def test_dedicated_customer_repr_is_an_alias() -> None:
    from config.settings import Secret

    customer = DedicatedCustomer(email=Secret("someone@example.com"), password=Secret("pw-12345"))
    text = f"{customer!r} {customer}"
    assert "someone" not in text
    assert "pw-12345" not in text
    assert "dedicated-customer" in text
