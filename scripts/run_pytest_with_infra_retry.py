"""Infrastructure retry wrapper around one pytest invocation (R-RETRY-02, R-RETRY-03).

Runs pytest once. Only a retry-eligible infrastructure failure repeats the whole invocation, and
at most once:

* pytest produced no result and was terminated abnormally (exit code outside 0..5, no JUnit), or
* every failed test carries a DNS/TLS/connection error or a 502/503/504 signal AND the preflight
  probe (GET only, UI and `/api/`) confirms a connection error or 502/503/504.

Assertion failures, timeouts, HTTP 4xx, and test-code errors are never retried; error-message
text alone never triggers a retry because the preflight must confirm it. The wrapper refuses to
run state-changing scenarios (R-STATE-05). It writes only a sanitized classification to
`run-metadata.json`, keeps the first-attempt JUnit file, and warns visibly after a successful
retry. Preflight output contains signal classes only, never bodies or headers (R-ART-05).

Usage: python -m scripts.run_pytest_with_infra_retry [--allow-no-tests] -- <pytest arguments>
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import httpx

from clients.prestashop_webservice_client import (
    PrestaShopWebserviceClient,
    WebserviceHttpError,
    WebserviceTransportError,
)
from config.settings import (
    ALLURE_RESULTS_DIR,
    API_TIMEOUT_S,
    PRESTASHOP_READ_API_KEY_VAR,
    RUN_METADATA_FILE,
    TEST_RESULTS_DIR,
    ConfigurationError,
    Secret,
    load_settings,
    require_secret,
)
from scripts.check_run_outputs import RETRY_FIRST_ATTEMPT_DIR
from support.redaction import redact_text
from support.run_metadata import outcome_name, write_run_metadata

STATE_CHANGING_MARKERS: Final = ("registration", "order_confirmation")
CONFIRMING_SIGNALS: Final = frozenset({"connection_error", "http_502", "http_503", "http_504"})
MAX_LISTED_TESTS: Final = 50
_MAX_PYTEST_EXIT_CODE: Final = 5
_NO_TESTS_EXIT_CODE: Final = 5
_CONNECTION_ERRORS: Final = ("ConnectError", "ConnectTimeout")

_ASSERTION: Final = re.compile(r"^\s*(?:assert\b|AssertionError)")
_WAIT_TIMEOUT: Final = re.compile(r"Timeout\s*>?\s*[\d.]+\s*(?:ms|s)\b", re.IGNORECASE)
_HTTP_5XX: Final = re.compile(r"\bHTTP (?:502|503|504)\b")
_CONNECTION: Final = re.compile(
    r"failed: (?:ConnectError|ConnectTimeout)\b"
    r"|net::ERR_(?:NAME_NOT_RESOLVED|CONNECTION_\w+|CERT_\w+|SSL_\w+|ADDRESS_UNREACHABLE"
    r"|INTERNET_DISCONNECTED)"
)


class StateChangingRunError(RuntimeError):
    """The retry wrapper must never run an R-STATE scenario (R-STATE-05)."""


@dataclass(frozen=True, slots=True)
class Preflight:
    ui: str
    api: str

    def confirms_infrastructure_failure(self) -> bool:
        return self.ui in CONFIRMING_SIGNALS or self.api in CONFIRMING_SIGNALS


@dataclass(frozen=True, slots=True)
class Decision:
    classification: str
    reason: str
    failure_types: tuple[str, ...] = ()

    @property
    def retry(self) -> bool:
        return self.classification == "retry_eligible_infrastructure"


def status_signal(status: int) -> str:
    if status in (502, 503, 504):
        return f"http_{status}"
    if 400 <= status < 500:
        return "http_4xx"
    if status >= 500:
        return "http_5xx_other"
    return "ok"


def _error_signal(error: httpx.HTTPError | WebserviceTransportError) -> str:
    name = error.error_type if isinstance(error, WebserviceTransportError) else type(error).__name__
    return "connection_error" if name in _CONNECTION_ERRORS else "transport_error"


def probe_ui(base_url: str, transport: httpx.BaseTransport | None = None) -> str:
    try:
        with (
            httpx.Client(timeout=API_TIMEOUT_S, transport=transport, follow_redirects=True) as c,
            c.stream("GET", base_url) as response,
        ):
            return status_signal(response.status_code)
    except httpx.HTTPError as error:
        return _error_signal(error)


def probe_api(
    api_url: str, api_key: Secret | None, transport: httpx.BaseTransport | None = None
) -> str:
    if api_key is None:
        return "skipped"
    client = PrestaShopWebserviceClient(api_url, api_key, transport=transport)
    try:
        client.request("GET", "")
    except WebserviceHttpError as error:
        return status_signal(error.status)
    except WebserviceTransportError as error:
        return _error_signal(error)
    finally:
        client.close()
    return "ok"


def run_preflight(
    environ: Mapping[str, str], transport: httpx.BaseTransport | None = None
) -> Preflight:
    try:
        settings = load_settings(environ)
    except ConfigurationError:
        return Preflight(ui="skipped", api="skipped")
    try:
        key: Secret | None = require_secret(PRESTASHOP_READ_API_KEY_VAR, environ)
    except ConfigurationError:
        key = None
    return Preflight(
        ui=probe_ui(settings.base_url, transport),
        api=probe_api(settings.api_url, key, transport),
    )


def failure_signal(message: str) -> str | None:
    """Infrastructure signal of one failure message; assertions and timeouts never qualify."""
    if _ASSERTION.search(message) or _WAIT_TIMEOUT.search(message):
        return None
    if _HTTP_5XX.search(message):
        return "http_5xx"
    if _CONNECTION.search(message):
        return "connection_error"
    return None


def failed_tests(junit: Path) -> list[tuple[str, str]] | None:
    """(test id, failure message) of every failed or errored test; None without a readable file."""
    try:
        root = ET.parse(junit).getroot()
    except OSError, ET.ParseError:
        return None
    failed: list[tuple[str, str]] = []
    for case in root.iter("testcase"):
        for child in case:
            if child.tag in ("failure", "error"):
                test_id = f"{case.get('classname', '')}::{case.get('name', '')}"
                failed.append((test_id, child.get("message", "")))
                break
    return failed


def decide(
    exit_code: int, failures: list[tuple[str, str]] | None, preflight: Preflight
) -> Decision:
    if exit_code == 0:
        return Decision("none", "passed")
    if failures is None:
        if not 0 <= exit_code <= _MAX_PYTEST_EXIT_CODE:
            return Decision("retry_eligible_infrastructure", "terminated_without_result")
        return Decision("not_eligible", "no_result_but_pytest_exited_normally")
    if exit_code != 1 or not failures:
        return Decision("not_eligible", "not_a_test_failure")
    signals = [failure_signal(message) for _, message in failures]
    if not all(signals):
        return Decision("not_eligible", "failure_without_infrastructure_signal")
    if not preflight.confirms_infrastructure_failure():
        return Decision("not_eligible", "preflight_did_not_confirm")
    return Decision(
        "retry_eligible_infrastructure",
        "signal_confirmed_by_preflight",
        tuple(sorted({s for s in signals if s})),
    )


def ensure_not_state_changing(pytest_args: Sequence[str], environ: Mapping[str, str]) -> None:
    # "not registration" excludes the scenario; only a positive mention is refused.
    text = " ".join(pytest_args)
    for marker in STATE_CHANGING_MARKERS:
        text = re.sub(rf"\bnot\s+{marker}\b", "", text)
    suite = environ.get("TEST_SUITE", "")
    if suite == "scheduled_registration" or any(
        re.search(rf"\b{marker}\b", text) for marker in STATE_CHANGING_MARKERS
    ):
        raise StateChangingRunError("The retry wrapper is never used for R-STATE jobs")


def _patch_metadata(base: Path, update: Mapping[str, Any]) -> None:
    for directory in (TEST_RESULTS_DIR, ALLURE_RESULTS_DIR):
        path = base / directory / RUN_METADATA_FILE
        if directory == ALLURE_RESULTS_DIR and not path.parent.is_dir():
            continue
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
        except OSError, ValueError:
            current = {}
        write_run_metadata(path, {**current, **update})


def run_pytest(pytest_args: Sequence[str]) -> int:
    return subprocess.run([sys.executable, "-m", "pytest", *pytest_args], check=False).returncode


def _retry_details(
    environ: Mapping[str, str],
    decision: Decision,
    preflight: Preflight | None,
    first_exit: int,
    failures: list[tuple[str, str]] | None,
    retried: bool,
) -> dict[str, Any]:
    listed = [redact_text(test_id) for test_id, _ in (failures or [])][:MAX_LISTED_TESTS]
    return {
        "attempts": 2 if retried else 1,
        "retried": retried,
        "source_job": redact_text(environ.get("GITHUB_JOB", "")) or None,
        "first_attempt_outcome": outcome_name(first_exit),
        "reason": decision.reason,
        "failure_types": list(decision.failure_types),
        "preflight": {"ui": preflight.ui, "api": preflight.api} if preflight else None,
        "runner": "available",
        "failed_tests_first_attempt": listed,
    }


def execute(
    pytest_args: Sequence[str],
    *,
    allow_no_tests: bool = False,
    base: Path = Path(),
    environ: Mapping[str, str] | None = None,
    runner: Callable[[Sequence[str]], int] = run_pytest,
    preflight_probe: Callable[[Mapping[str, str]], Preflight] = run_preflight,
) -> int:
    env = os.environ if environ is None else environ
    ensure_not_state_changing(pytest_args, env)
    junit = base / TEST_RESULTS_DIR / "junit.xml"
    junit.unlink(missing_ok=True)
    first_exit = runner(pytest_args)
    if first_exit == 0 or (allow_no_tests and first_exit == _NO_TESTS_EXIT_CODE):
        _patch_metadata(base, {"retry_classification": "none"})
        return 0

    failures = failed_tests(junit)
    preflight = preflight_probe(env)
    decision = decide(first_exit, failures, preflight)
    if not decision.retry:
        details = _retry_details(env, decision, preflight, first_exit, failures, retried=False)
        _patch_metadata(base, {"retry_classification": "not_eligible", "retry": details})
        return first_exit

    kept = base / RETRY_FIRST_ATTEMPT_DIR
    kept.mkdir(parents=True, exist_ok=True)
    if junit.is_file():
        shutil.copyfile(junit, kept / "junit.xml")
    shutil.rmtree(base / ALLURE_RESULTS_DIR, ignore_errors=True)
    sys.stderr.write("Infrastructure failure confirmed by preflight; repeating pytest once.\n")
    final_exit = runner(pytest_args)
    details = _retry_details(env, decision, preflight, first_exit, failures, retried=True)
    _patch_metadata(
        base, {"retry_classification": "retry_eligible_infrastructure", "retry": details}
    )
    if final_exit == 0:
        sys.stderr.write(
            "::warning title=Infrastructure retry::The first attempt failed with a confirmed "
            "infrastructure problem and the retry passed. This counts towards the flaky-test "
            "rules (R-RETRY-03); see run-metadata.json and retry-first-attempt/junit.xml.\n"
        )
    return final_exit


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-no-tests", action="store_true")
    parser.add_argument("pytest_args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    pytest_args = args.pytest_args[1:] if args.pytest_args[:1] == ["--"] else args.pytest_args
    try:
        return execute(pytest_args, allow_no_tests=args.allow_no_tests)
    except StateChangingRunError as error:
        sys.stderr.write(f"{error}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
