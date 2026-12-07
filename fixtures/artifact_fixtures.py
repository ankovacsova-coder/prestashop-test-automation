"""Artifact fixtures (R-ART-01 to R-ART-03) and context routing by marker.

`create_context` is used by the root `context` fixture, so a UI test always runs in the context
created by the fixture its markers require, before any navigation:

- any sensitive marker -> `sensitive_artifacts_disabled` (never recording; safe text summary);
- `catalog`/`cart` without a sensitive marker -> `non_sensitive_failure_artifacts`;
- otherwise a plain context (recording is globally off).
"""

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import allure
import pytest
from playwright.sync_api import BrowserContext

from config.reporting_policy import ArtifactType
from config.settings import FAILURE_ARTIFACTS_SUBDIR, TEST_RESULTS_DIR
from support.artifact_policy import (
    ArtifactMode,
    allowed_failure_artifacts,
    artifact_mode,
    artifact_slug,
    current_suite,
)
from support.failure_artifacts import FailureArtifactRecorder
from support.ids import current_run_id
from support.redaction import redact_text
from support.reporting_hooks import REPORTS_KEY, SNAPSHOT_KEY, anonymized_url

_RECORDING_OPTIONS = ("--tracing", "--video", "--screenshot")
_RECORDING_CONTEXT_ARGS = ("record_video_dir", "record_har_path", "storage_state")
ORDER_CONFIRMATION_MARKER = "order_confirmation"


def _mode(item: pytest.Item) -> ArtifactMode:
    return artifact_mode(marker.name for marker in item.iter_markers())


def recording_problems(config: pytest.Config, context_args: dict[str, Any]) -> list[str]:
    problems = [
        f"{option} is not off" for option in _RECORDING_OPTIONS if config.getoption(option) != "off"
    ]
    problems += [f"{name} is set" for name in _RECORDING_CONTEXT_ARGS if context_args.get(name)]
    return problems


def _failed(item: pytest.Item) -> bool:
    return any(report.failed for report in item.stash.get(REPORTS_KEY, {}).values())


def safe_summary(item: pytest.Item, context: BrowserContext) -> str:
    """Safe text summary (R-ART-02): step, status, anonymized URL, run id.

    Values come from the snapshot taken when the call phase finished; the live context is only a
    fallback, because fixture teardown (e.g. cart cleanup) may already have navigated away.
    The order-confirmation test gets no URL line at all: even without its query string, the
    post-confirmation URL is not published (R-STATE-05).
    """
    snapshot = item.stash.get(SNAPSHOT_KEY, None)
    if snapshot is None:
        snapshot = {
            "step": redact_text(item.name),
            "status": "failed" if _failed(item) else "passed",
            "url": anonymized_url(item),
        }
    lines = [f"step: {snapshot['step']}", f"status: {snapshot['status']}"]
    if item.get_closest_marker(ORDER_CONFIRMATION_MARKER) is None:
        lines.append(f"url: {snapshot['url']}")
    lines.append(f"run_id: {current_run_id()}")
    return "\n".join(lines) + "\n"


@pytest.fixture
def sensitive_artifacts_disabled(
    request: pytest.FixtureRequest,
    new_context: Any,
    browser_context_args: dict[str, Any],
) -> Iterator[BrowserContext]:
    """Context without any recording, created before navigation (R-ART-01)."""
    problems = recording_problems(request.config, browser_context_args)
    if problems:
        pytest.fail(
            f"Recording must be off for sensitive scenarios (R-ART-01): {'; '.join(problems)}",
            pytrace=False,
        )
    context: BrowserContext = new_context()
    yield context
    allure.attach(
        safe_summary(request.node, context),
        name="safe-summary",
        attachment_type=allure.attachment_type.TEXT,
    )


@pytest.fixture
def non_sensitive_failure_artifacts(
    request: pytest.FixtureRequest,
    new_context: Any,
) -> Iterator[BrowserContext]:
    """Recording for `catalog`/`cart` tests; artifacts are kept only for a failed test (R-ART-03).

    Refuses tests with a sensitive marker. The artifact types come from the reporting policy of
    `TEST_SUITE`; an unset or unknown suite keeps nothing.
    """
    if _mode(request.node) is not ArtifactMode.NON_SENSITIVE:
        pytest.fail(
            "non_sensitive_failure_artifacts is only for catalog/cart tests without a "
            "sensitive marker (R-ART-01, R-ART-03)",
            pytrace=False,
        )
    allowed = allowed_failure_artifacts(current_suite(os.environ))
    if not allowed:
        context: BrowserContext = new_context()
        yield context
        return
    video_dir = (
        Path(tempfile.mkdtemp(prefix="pw-video-")) if ArtifactType.VIDEO in allowed else None
    )
    kwargs: dict[str, Any] = {"record_video_dir": str(video_dir)} if video_dir else {}
    context = new_context(**kwargs)
    config = request.config
    output = Path(config.invocation_params.dir) / str(
        config.getoption("--output", default=TEST_RESULTS_DIR)
    )
    recorder = FailureArtifactRecorder(
        allowed,
        output / FAILURE_ARTIFACTS_SUBDIR / artifact_slug(request.node.nodeid),
        video_dir,
    )
    recorder.attach(context)
    yield context
    recorder.finish(context, failed=_failed(request.node))


def create_context(request: pytest.FixtureRequest) -> BrowserContext:
    mode = _mode(request.node)
    if mode is ArtifactMode.SENSITIVE:
        context: BrowserContext = request.getfixturevalue("sensitive_artifacts_disabled")
    elif mode is ArtifactMode.NON_SENSITIVE:
        context = request.getfixturevalue("non_sensitive_failure_artifacts")
    else:
        context = request.getfixturevalue("new_context")()
    return context
