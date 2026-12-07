"""Order-confirmation guard (R-STATE-03, R-STATE-04, R-PAR-03, strategy 4.2) and its layers."""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from config.settings import PROJECT_ROOT
from fixtures.customer_fixtures import split_order_confirmation_items, split_registration_items
from support.state_guards import dispatch_inputs, order_confirmation_problems

ORDER_TEST = PROJECT_ROOT / "tests" / "ui" / "test_order_confirmation.py"
MARKEXPR = "order_confirmation"


def _event(tmp_path: Path, payload: object) -> str:
    path = tmp_path / "event.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return str(path)


def _inputs(**changes: object) -> dict[str, object]:
    return {"suite": "pre_submission", "confirm_order": True, "test_env": "training", **changes}


def _allowed_env(tmp_path: Path, **input_changes: object) -> dict[str, str]:
    return {
        "GITHUB_ACTIONS": "true",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_EVENT_PATH": _event(tmp_path, {"inputs": _inputs(**input_changes)}),
        "GITHUB_JOB": "order_confirmation",
        "TEST_SUITE": "pre_submission",
        "ORDER_CONFIRMATION_LOCK": "prestashop-dedicated-account",
    }


def test_all_conditions_met_allows_order_confirmation(tmp_path: Path) -> None:
    assert order_confirmation_problems(_allowed_env(tmp_path), MARKEXPR, None) == []
    assert order_confirmation_problems(_allowed_env(tmp_path), f" {MARKEXPR} ", 0) == []


def test_string_true_input_is_accepted(tmp_path: Path) -> None:
    env = _allowed_env(tmp_path, confirm_order="true")
    assert order_confirmation_problems(env, MARKEXPR, None) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"GITHUB_ACTIONS": ""}, "not running in GitHub Actions"),
        ({"GITHUB_EVENT_NAME": "schedule"}, "trigger is not workflow_dispatch"),
        ({"GITHUB_EVENT_NAME": "pull_request"}, "trigger is not workflow_dispatch"),
        ({"GITHUB_JOB": "pre_submission-critical"}, "job is not order_confirmation"),
        ({"ORDER_CONFIRMATION_LOCK": ""}, "ORDER_CONFIRMATION_LOCK is not"),
        ({"ORDER_CONFIRMATION_LOCK": "prestashop-registration"}, "ORDER_CONFIRMATION_LOCK"),
        ({"PYTEST_XDIST_WORKER": "gw0"}, "more than one worker"),
    ],
)
def test_each_unmet_environment_condition_is_reported(
    tmp_path: Path, change: dict[str, str], expected: str
) -> None:
    env = {**_allowed_env(tmp_path), **change}
    problems = order_confirmation_problems(env, MARKEXPR, None)
    assert len(problems) == 1
    assert expected in problems[0]


@pytest.mark.parametrize(
    ("input_change", "expected"),
    [
        ({"confirm_order": False}, "input confirm_order is not true"),
        ({"confirm_order": "false"}, "input confirm_order is not true"),
        ({"confirm_order": "True"}, "input confirm_order is not true"),
        ({"confirm_order": 1}, "input confirm_order is not true"),
        ({"confirm_order": None}, "input confirm_order is not true"),
        ({"suite": "nightly"}, "input suite is not pre_submission"),
        ({"suite": "diagnostic"}, "input suite is not pre_submission"),
    ],
)
def test_each_unmet_input_is_reported(
    tmp_path: Path, input_change: dict[str, object], expected: str
) -> None:
    problems = order_confirmation_problems(_allowed_env(tmp_path, **input_change), MARKEXPR, None)
    assert problems == [expected]


def test_inputs_are_read_from_the_payload_not_from_the_environment(tmp_path: Path) -> None:
    env = {
        **_allowed_env(tmp_path, confirm_order=False),
        "INPUT_CONFIRM_ORDER": "true",
        "confirm_order": "true",
    }
    assert order_confirmation_problems(env, MARKEXPR, None) == ["input confirm_order is not true"]


@pytest.mark.parametrize("content", ["not json", "[]", '{"inputs": 5}', '{"inputs": []}'])
def test_unreadable_payload_has_no_inputs(tmp_path: Path, content: str) -> None:
    path = tmp_path / "event.json"
    path.write_text(content, encoding="utf-8")
    assert dispatch_inputs({"GITHUB_EVENT_PATH": str(path)}) == {}
    assert dispatch_inputs({"GITHUB_EVENT_PATH": str(tmp_path / "missing.json")}) == {}
    assert dispatch_inputs({}) == {}


def test_missing_payload_fails_both_input_conditions(tmp_path: Path) -> None:
    env = {**_allowed_env(tmp_path), "GITHUB_EVENT_PATH": ""}
    assert order_confirmation_problems(env, MARKEXPR, None) == [
        "input confirm_order is not true",
        "input suite is not pre_submission",
    ]


@pytest.mark.parametrize(
    "markexpr",
    [None, "", "order_confirmation or smoke", "p1", "order_confirmation and p1", "registration"],
)
def test_marker_expression_must_be_exactly_order_confirmation(
    tmp_path: Path, markexpr: str | None
) -> None:
    problems = order_confirmation_problems(_allowed_env(tmp_path), markexpr, None)
    assert problems == ["marker expression is not exactly 'order_confirmation'"]


@pytest.mark.parametrize("numprocesses", [1, 4])
def test_xdist_workers_are_refused(tmp_path: Path, numprocesses: int) -> None:
    problems = order_confirmation_problems(_allowed_env(tmp_path), MARKEXPR, numprocesses)
    assert problems == ["more than one worker (pytest-xdist is active)"]


def test_local_run_reports_every_condition_without_values() -> None:
    problems = order_confirmation_problems({"STANDARD_CUSTOMER_EMAIL": "x@example.com"}, "", None)
    assert len(problems) == 7
    assert all("x@example.com" not in problem for problem in problems)


# --- collection layer --------------------------------------------------------------------------


class _Item:
    def __init__(self, *markers: str) -> None:
        self._markers = set(markers)

    def get_closest_marker(self, name: str) -> object | None:
        return SimpleNamespace(name=name) if name in self._markers else None


def test_order_items_are_deselected_unless_allowed() -> None:
    order, checkout, login = _Item("order_confirmation", "p1"), _Item("checkout"), _Item("login")
    items: Any = [order, checkout, login]
    kept: Any
    dropped: Any
    kept, dropped = split_order_confirmation_items(items, allowed=False)
    assert (kept, dropped) == ([checkout, login], [order])
    kept, dropped = split_order_confirmation_items(items, allowed=True)
    assert (kept, dropped) == ([order, checkout, login], [])


def test_registration_permission_never_keeps_order_items() -> None:
    order = _Item("order_confirmation", "p1")
    items: Any = [order]
    kept: Any
    dropped: Any
    kept, _ = split_registration_items(items, allowed=True)
    kept, dropped = split_order_confirmation_items(kept, allowed=False)
    assert (kept, dropped) == ([], [order])


# --- the test under the guard ------------------------------------------------------------------


def test_order_test_uses_the_guard_and_has_no_suite_marker() -> None:
    text = ORDER_TEST.read_text(encoding="utf-8")
    assert "pytestmark = [pytest.mark.order_confirmation, pytest.mark.p1]" in text
    for suite_marker in ("smoke", "regression", "quarantine"):
        assert f"pytest.mark.{suite_marker}" not in text
    signature = text.split("def test_", 1)[1].split(") -> None:", 1)[0]
    parameters = [line.strip() for line in signature.splitlines()[1:] if line.strip()]
    assert parameters[0] == "order_confirmation_enabled: None,"
    assert "logged_in_customer: str," in parameters


def test_order_test_never_writes_or_leaks_the_order() -> None:
    text = ORDER_TEST.read_text(encoding="utf-8")
    code = text.split('"""', 2)[2]
    for forbidden in (
        "expect(",
        "page.url",
        ".url",
        "retry",
        "rerun",
        "wait_for_timeout",
        "api_post",
        "api_put",
        "api_delete",
        "fill(",
        "select_option(",
        "STANDARD_CUSTOMER",
    ):
        assert forbidden not in code, forbidden
    confirmation = code.split("checkout.confirm_order()", 1)[1]
    assert "inner_text" not in confirmation
    assert "text_content" not in confirmation
    assert "all_text_contents" not in confirmation
