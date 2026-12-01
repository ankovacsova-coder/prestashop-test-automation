"""Infrastructure retry wrapper (R-RETRY-02, R-RETRY-03); all network calls are mocked."""

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import httpx
import pytest

from config.settings import Secret
from scripts import run_pytest_with_infra_retry as wrapper
from scripts.run_pytest_with_infra_retry import Preflight

OK = Preflight(ui="ok", api="ok")
DOWN = Preflight(ui="http_503", api="ok")
ARGS = ["tests/ui", "-m", "smoke"]


def _junit(path: Path, failures: Sequence[str]) -> None:
    cases = "".join(
        f'<testcase classname="tests.ui.test_x" name="test_{i}">'
        f'<failure message="{message}"/></testcase>'
        for i, message in enumerate(failures)
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"<testsuites><testsuite>{cases}</testsuite></testsuites>", encoding="utf-8")


class FakeRunner:
    """Replays pytest exit codes and the failures each attempt writes to JUnit."""

    def __init__(self, base: Path, attempts: Sequence[tuple[int, Sequence[str] | None]]) -> None:
        self.base = base
        self.attempts = list(attempts)
        self.calls = 0

    def __call__(self, args: Sequence[str]) -> int:
        exit_code, failures = self.attempts[self.calls]
        self.calls += 1
        results = self.base / "test-results"
        results.mkdir(parents=True, exist_ok=True)
        if failures is not None:
            _junit(results / "junit.xml", failures)
        (results / "run-metadata.json").write_text(
            json.dumps({"outcome": "failed" if exit_code else "passed"}), encoding="utf-8"
        )
        return exit_code


def _run(
    base: Path,
    runner: FakeRunner,
    preflight: Preflight = OK,
    args: Sequence[str] = ARGS,
    **kwargs: bool,
) -> int:
    probe: Callable[[Mapping[str, str]], Preflight] = lambda _env: preflight  # noqa: E731
    return wrapper.execute(
        args, base=base, environ={"GITHUB_JOB": "pr_smoke"}, runner=runner,
        preflight_probe=probe, **kwargs,
    )  # fmt: skip


def _metadata(base: Path) -> dict[str, object]:
    return dict(
        json.loads((base / "test-results" / "run-metadata.json").read_text(encoding="utf-8"))
    )


def test_passing_run_is_never_repeated(tmp_path: Path) -> None:
    runner = FakeRunner(tmp_path, [(0, [])])
    assert _run(tmp_path, runner) == 0
    assert runner.calls == 1
    assert _metadata(tmp_path)["retry_classification"] == "none"


@pytest.mark.parametrize(
    "message",
    [
        "assert 'a' == 'b'",
        "AssertionError: HTTP 503 shown on the page",
        "playwright._impl._errors.TimeoutError: Locator.click: Timeout 10000ms exceeded.",
        "Failed: Timeout >120.0s",
        "clients.WebserviceHttpError: GET /api/products returned HTTP 404",
        "ValueError: bad test data",
    ],
)
def test_other_failures_are_never_retried_even_when_the_store_is_down(
    tmp_path: Path, message: str
) -> None:
    runner = FakeRunner(tmp_path, [(1, [message])])
    assert _run(tmp_path, runner, DOWN) == 1
    assert runner.calls == 1
    metadata = _metadata(tmp_path)
    assert metadata["retry_classification"] == "not_eligible"
    assert metadata["retry"]["retried"] is False  # type: ignore[index]


def test_error_text_alone_does_not_trigger_a_retry(tmp_path: Path) -> None:
    message = "clients.WebserviceHttpError: GET /api/products returned HTTP 503"
    runner = FakeRunner(tmp_path, [(1, [message])])
    assert _run(tmp_path, runner, OK) == 1
    assert runner.calls == 1
    assert _metadata(tmp_path)["retry"]["reason"] == "preflight_did_not_confirm"  # type: ignore[index]


def test_one_unsignalled_failure_blocks_the_retry(tmp_path: Path) -> None:
    messages = ["x returned HTTP 502", "assert 1 == 2"]
    runner = FakeRunner(tmp_path, [(1, messages)])
    assert _run(tmp_path, runner, DOWN) == 1
    assert runner.calls == 1


@pytest.mark.parametrize(
    ("message", "preflight"),
    [
        ("GET /api/ returned HTTP 502", Preflight("ok", "http_502")),
        ("GET /api/ returned HTTP 504", Preflight("http_504", "ok")),
        ("GET /api/x failed: ConnectError", Preflight("connection_error", "ok")),
        (
            "Page.goto: net::ERR_NAME_NOT_RESOLVED at https://shop",
            Preflight("ok", "connection_error"),
        ),
    ],
)
def test_confirmed_infrastructure_failure_is_repeated_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], message: str, preflight: Preflight
) -> None:
    runner = FakeRunner(tmp_path, [(1, [message]), (0, [])])
    assert _run(tmp_path, runner, preflight) == 0
    assert runner.calls == 2
    assert "::warning title=Infrastructure retry::" in capsys.readouterr().err
    metadata = _metadata(tmp_path)
    assert metadata["retry_classification"] == "retry_eligible_infrastructure"
    retry = metadata["retry"]
    assert retry["retried"] is True  # type: ignore[index]
    assert retry["attempts"] == 2  # type: ignore[index]
    assert retry["first_attempt_outcome"] == "failed"  # type: ignore[index]
    assert (tmp_path / "retry-first-attempt" / "junit.xml").is_file()


def test_a_failed_retry_is_not_repeated_again(tmp_path: Path) -> None:
    message = "GET /api/ returned HTTP 503"
    runner = FakeRunner(tmp_path, [(1, [message]), (1, [message]), (0, [])])
    assert _run(tmp_path, runner, DOWN) == 1
    assert runner.calls == 2


def test_terminated_pytest_without_result_is_retried(tmp_path: Path) -> None:
    runner = FakeRunner(tmp_path, [(-9, None), (0, [])])
    assert _run(tmp_path, runner, OK) == 0
    assert runner.calls == 2


def test_internal_or_usage_errors_are_not_retried(tmp_path: Path) -> None:
    runner = FakeRunner(tmp_path, [(3, None), (0, [])])
    assert _run(tmp_path, runner, DOWN) == 3
    assert runner.calls == 1


def test_stale_junit_does_not_hide_a_missing_result(tmp_path: Path) -> None:
    _junit(tmp_path / "test-results" / "junit.xml", ["assert 0"])
    runner = FakeRunner(tmp_path, [(-9, None), (0, [])])
    assert _run(tmp_path, runner, OK) == 0
    assert runner.calls == 2


def test_no_tests_collected_is_a_success_only_when_allowed(tmp_path: Path) -> None:
    assert _run(tmp_path, FakeRunner(tmp_path, [(5, None)]), allow_no_tests=True) == 0
    assert _run(tmp_path, FakeRunner(tmp_path, [(5, None)])) == 5


@pytest.mark.parametrize(
    "args",
    [["tests/ui", "-m", "registration"], ["-m", "smoke or order_confirmation"]],
)
def test_state_changing_scenarios_are_refused(tmp_path: Path, args: list[str]) -> None:
    runner = FakeRunner(tmp_path, [(0, [])])
    with pytest.raises(wrapper.StateChangingRunError):
        _run(tmp_path, runner, args=args)
    assert runner.calls == 0


def test_registration_job_is_refused_by_suite_name(tmp_path: Path) -> None:
    with pytest.raises(wrapper.StateChangingRunError):
        wrapper.ensure_not_state_changing(ARGS, {"TEST_SUITE": "scheduled_registration"})


def test_excluding_state_changing_markers_is_allowed() -> None:
    wrapper.ensure_not_state_changing(
        ["-m", "smoke and not registration and not order_confirmation"], {}
    )


# --- preflight (GET only, signal classes only) -------------------------------------------------


def _transport(
    handler: Callable[[httpx.Request], httpx.Response], seen: list[httpx.Request]
) -> httpx.MockTransport:
    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    return httpx.MockTransport(record)


@pytest.mark.parametrize(
    ("status", "signal"),
    [(200, "ok"), (302, "ok"), (404, "http_4xx"), (502, "http_502"), (503, "http_503"),
     (504, "http_504"), (500, "http_5xx_other")],
)  # fmt: skip
def test_status_signals(status: int, signal: str) -> None:
    assert wrapper.status_signal(status) == signal


def test_probes_send_only_get_and_report_signal_classes() -> None:
    seen: list[httpx.Request] = []
    transport = _transport(lambda _r: httpx.Response(503, text="secret body"), seen)
    assert wrapper.probe_ui("https://shop.example/", transport) == "http_503"
    assert wrapper.probe_api("https://shop.example/api/", Secret("k" * 8), transport) == "http_503"
    assert {request.method for request in seen} == {"GET"}
    assert len(seen) == 2


def test_connection_errors_are_classified() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("dns failure", request=request)

    transport = httpx.MockTransport(refuse)
    assert wrapper.probe_ui("https://shop.example/", transport) == "connection_error"
    assert wrapper.probe_api("https://shop.example/api/", Secret("k" * 8), transport) == (
        "connection_error"
    )


def test_api_client_errors_are_not_confirming() -> None:
    transport = httpx.MockTransport(lambda _r: httpx.Response(401))
    assert wrapper.probe_api("https://shop.example/api/", Secret("k" * 8), transport) == "http_4xx"
    assert wrapper.probe_api("https://shop.example/api/", None, transport) == "skipped"


def test_run_preflight_uses_training_urls_and_skips_without_configuration() -> None:
    seen: list[httpx.Request] = []
    transport = _transport(lambda _r: httpx.Response(200), seen)
    result = wrapper.run_preflight(
        {"TEST_ENV": "training", "PRESTASHOP_READ_API_KEY": "k" * 8}, transport
    )
    assert result == Preflight(ui="ok", api="ok")
    assert [r.url.path for r in seen] == ["/", "/api/"]
    assert wrapper.run_preflight({}, transport) == Preflight(ui="skipped", api="skipped")
    no_key = wrapper.run_preflight({"TEST_ENV": "training"}, transport)
    assert no_key.api == "skipped"
