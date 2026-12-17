"""Pytest plugin: redaction of reports and raw results, trace guard, and run metadata.

Registered through the root `conftest.py`. Guards R-ART-04 to R-ART-06 and R-ART-09: everything
written to JUnit XML, pytest-html, `allure-results/`, and `run-metadata.json` is redacted, and
trace archives, HAR files, and storage state never survive a session.
"""

import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import pytest

from config.settings import (
    ALLURE_RESULTS_DIR,
    ORDER_CONFIRMATION_JOB,
    REGISTRATION_SUITE,
    RUN_METADATA_FILE,
    TEST_RESULTS_DIR,
)
from support.artifact_policy import current_suite, purge_forbidden_artifacts
from support.redaction import (
    find_leaks,
    known_secret_values,
    redact_text,
    strip_query,
    unsafe_identifier,
)
from support.results_redaction import redact_allure_results
from support.run_metadata import (
    JUNIT_ID_LABEL,
    MetadataLeakError,
    build_run_metadata,
    render_summary,
    write_run_metadata,
)
from support.triage import junit_id

REPORTS_KEY: Final = pytest.StashKey[dict[str, pytest.TestReport]]()
SNAPSHOT_KEY: Final = pytest.StashKey[dict[str, str]]()
BROWSER_KEY: Final = pytest.StashKey[tuple[str, str]]()
_STARTED_KEY: Final = pytest.StashKey[datetime]()

# Only these keys may reach the pytest-html Environment table and the console header.
ALLOWED_METADATA_KEYS: Final = ("Python", "Platform", "Packages", "Plugins")
_SHA: Final = re.compile(r"^[0-9a-f]{40}$")
# R-EVID-03: the test identity shared by JUnit XML, the job summary, Allure, and triage records.
# R-ART-06: the live pytest log is not covered by the leak gate, so test ids must be safe up front.
_STORE_TEST_PATHS: Final = ("tests/ui/", "tests/api/")


def unsafe_parameter_id(item: pytest.Item) -> bool:
    """E-shop tests only; unit tests use synthetic look-alike values and never reach the store."""
    callspec = getattr(item, "callspec", None)
    if callspec is None or not item.nodeid.startswith(_STORE_TEST_PATHS):
        return False
    value = str(callspec.id)
    return unsafe_identifier(value)


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(
    session: pytest.Session, config: pytest.Config, items: list[pytest.Item]
) -> None:
    prefix = getattr(config.option, "junitprefix", None)
    with_allure = config.pluginmanager.hasplugin("allure_pytest")
    unsafe: set[str] = set()
    for item in items:
        if unsafe_parameter_id(item):
            unsafe.add(item.nodeid.partition("[")[0])
        if with_allure:
            label = junit_id(item.nodeid, prefix)
            item.add_marker(pytest.mark.allure_label(label, label_type=JUNIT_ID_LABEL))
    if unsafe:
        pytest.exit(
            "R-ART-06: parametrized test ids may contain sensitive values; give these tests safe "
            "`ids=` aliases: " + ", ".join(sorted(unsafe)),
            returncode=pytest.ExitCode.USAGE_ERROR,
        )


def _redact_tuple(value: tuple[Any, ...]) -> tuple[Any, ...]:
    return tuple(redact_text(part) if isinstance(part, str) else part for part in value)


def _redact_longrepr(longrepr: Any) -> Any:
    if isinstance(longrepr, str):
        return redact_text(longrepr)
    if isinstance(longrepr, tuple):
        return _redact_tuple(longrepr)
    chain = getattr(longrepr, "chain", None)
    if chain is None:
        return longrepr
    for traceback_repr, crash, _ in chain:
        if crash is not None:
            crash.message = redact_text(crash.message)
        for entry in getattr(traceback_repr, "reprentries", ()):
            entry.lines = [redact_text(line) for line in entry.lines]
            location = getattr(entry, "reprfileloc", None)
            if location is not None:
                location.message = redact_text(location.message)
    longrepr.sections = [(name, redact_text(text)) for name, text in longrepr.sections]
    return longrepr


def redact_report(report: pytest.TestReport) -> None:
    """Redact failure text and captured output of one report in place (R-ART-06)."""
    if report.longrepr is not None:
        report.longrepr = _redact_longrepr(report.longrepr)
        text = report.longreprtext
        if find_leaks(text):
            report.longrepr = redact_text(text)
    report.sections[:] = [(name, redact_text(content)) for name, content in report.sections]


def anonymized_url(item: pytest.Item) -> str:
    """URL of the last open page without query string or credentials; `-` when unavailable."""
    context = getattr(item, "funcargs", {}).get("context")
    try:
        pages = [page for page in context.pages if not page.is_closed()] if context else []
        return redact_text(strip_query(pages[-1].url)) if pages else "-"
    except Exception:
        return "-"


def capture_snapshot(item: pytest.Item, report: pytest.TestReport) -> None:
    """Step, status and URL right after setup/call, before fixture teardown navigates away."""
    if report.when == "call" or (report.when == "setup" and report.failed):
        item.stash[SNAPSHOT_KEY] = {
            "step": redact_text(item.name),
            "status": "failed" if report.failed else "passed",
            "url": anonymized_url(item),
        }


@pytest.hookimpl(hookwrapper=True, trylast=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Any:
    # Innermost wrapper: allure-pytest, JUnit XML, and pytest-html read the redacted report.
    outcome = yield
    report: pytest.TestReport = outcome.get_result()
    redact_report(report)
    item.stash.setdefault(REPORTS_KEY, {})[report.when] = report
    capture_snapshot(item, report)


@pytest.hookimpl(trylast=True)
def pytest_metadata(metadata: dict[str, Any], config: pytest.Config) -> None:
    """Allowlist for the Environment table; `--metadata` and CI variables are dropped."""
    kept: dict[str, Any] = {key: metadata[key] for key in ALLOWED_METADATA_KEYS if key in metadata}
    metadata.clear()
    metadata.update(kept)


def pytest_sessionstart(session: pytest.Session) -> None:
    session.config.stash[_STARTED_KEY] = datetime.now(UTC)


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node: Any, error: object) -> None:
    info = getattr(node, "workeroutput", {}).get("browser")
    if info:
        node.config.stash[BROWSER_KEY] = (info[0], info[1])


def _git(root: Path, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def _test_revision(root: Path, environ: dict[str, str]) -> tuple[str | None, str | None]:
    sha = environ.get("GITHUB_SHA") or _git(root, "rev-parse", "HEAD")
    ref = environ.get("GITHUB_REF_NAME") or _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    return (sha if sha and _SHA.match(sha) else None), ref


def _worker_count(config: pytest.Config) -> int:
    count = getattr(config.option, "numprocesses", None)
    return count if isinstance(count, int) and count > 0 else 1


def _paths(config: pytest.Config) -> tuple[Path, Path]:
    base = Path(config.invocation_params.dir)
    output = base / str(config.getoption("--output", default=TEST_RESULTS_DIR))
    allure_option = getattr(config.option, "allure_report_dir", None)
    return output, base / (allure_option or ALLURE_RESULTS_DIR)


def _write_metadata(config: pytest.Config, exit_status: int, output: Path, allure: Path) -> None:
    environ = dict(os.environ)
    sha, ref = _test_revision(config.rootpath, environ)
    browser = config.stash.get(BROWSER_KEY, None)
    metadata = build_run_metadata(
        started_at=config.stash.get(_STARTED_KEY, datetime.now(UTC)),
        finished_at=datetime.now(UTC),
        suite=current_suite(environ),
        marker_expression=str(getattr(config.option, "markexpr", "") or ""),
        worker_count=_worker_count(config),
        browser_name=browser[0] if browser else None,
        browser_version=browser[1] if browser else None,
        exit_status=exit_status,
        test_sha=sha,
        test_ref=ref,
        environ=environ,
    )
    write_run_metadata(output / RUN_METADATA_FILE, metadata)
    if allure.is_dir():
        write_run_metadata(allure / RUN_METADATA_FILE, metadata)
    summary_path = environ.get("GITHUB_STEP_SUMMARY")
    # R-STATE-05: the registration and order-confirmation summaries hold only the run_id and a safe
    # statement, written by scripts/write_job_summary.py; the metadata is kept in run-metadata.json.
    if (
        summary_path
        and metadata["suite"] != REGISTRATION_SUITE
        and environ.get("GITHUB_JOB") != ORDER_CONFIRMATION_JOB
    ):
        with Path(summary_path).open("a", encoding="utf-8") as summary:
            summary.write(render_summary(metadata))


def _delete_files_with_secrets(config: pytest.Config) -> list[str]:
    """Second layer: remove a finished report that still contains a known secret value."""
    secrets = known_secret_values()
    deleted: list[str] = []
    base = Path(config.invocation_params.dir)
    candidates = [getattr(config.option, "xmlpath", None), config.getoption("htmlpath", None)]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate)
        path = path if path.is_absolute() else base / path
        if path.is_file() and any(
            s in path.read_text(encoding="utf-8", errors="ignore") for s in secrets
        ):
            path.unlink()
            deleted.append(path.name)
    return deleted


@pytest.hookimpl(hookwrapper=True, trylast=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> Any:
    yield
    config = session.config
    if hasattr(config, "workerinput"):
        browser = config.stash.get(BROWSER_KEY, None)
        if browser:
            getattr(config, "workeroutput")["browser"] = list(browser)  # noqa: B009
        return
    output, allure = _paths(config)
    purge_forbidden_artifacts(output)
    redact_allure_results(allure)
    problems = [
        f"{name} contained a secret value and was deleted"
        for name in _delete_files_with_secrets(config)
    ]
    try:
        _write_metadata(config, int(session.exitstatus), output, allure)
    except MetadataLeakError as error:
        problems.append(str(error))
    for problem in problems:
        sys.stderr.write(f"Artifact policy: {problem}\n")
    if problems:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
