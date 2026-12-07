"""Single source of reporting rules for every suite (R-REP-01); values from section 6.2."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final


class NotificationMode(StrEnum):
    NEVER = "never"
    ON_FAILURE = "on_failure"
    ALWAYS = "always"


class ArtifactType(StrEnum):
    """Recording artifacts permitted on failure for `catalog`/`cart` tests (R-ART-03).

    Trace is intentionally absent: it is never retained or uploaded (R-ART-04).
    """

    SCREENSHOT = "screenshot"
    VIDEO = "video"
    DOM_SNAPSHOT = "dom_snapshot"
    CONSOLE_LOG = "console_log"
    SANITIZED_NETWORK_LOG = "sanitized_network_log"


PROJECT_ALERTS_CHANNEL: Final = "project-private-test-alerts"
STAKEHOLDERS_CHANNEL: Final = "eshop-stakeholders"
# PR smoke feedback-time target (6.3); above the `pr_smoke` job timeout the CI run is red.
PR_SMOKE_FEEDBACK_TARGET_MINUTES: Final = 10

_NON_SENSITIVE_FAILURE_ARTIFACTS: Final = frozenset(ArtifactType)
_NO_ARTIFACTS: Final[frozenset[ArtifactType]] = frozenset()


@dataclass(frozen=True, slots=True)
class SuitePolicy:
    key: str
    metadata_retention_days: int
    """JUnit XML and run-metadata.json."""
    detailed_artifact_retention_days: int
    """HTML report and permitted failure artifacts."""
    failure_artifact_types: frozenset[ArtifactType]
    """Empty means only a safe text summary (R-ART-02)."""
    history_retention_days: int | None
    """Dashboard history; None means the suite creates no dashboard record (R-REP-03)."""
    notification_mode: NotificationMode
    notification_channels: tuple[str, ...]


_POLICIES: Final = (
    SuitePolicy(
        key="pr_smoke",
        metadata_retention_days=30,
        detailed_artifact_retention_days=7,
        failure_artifact_types=_NON_SENSITIVE_FAILURE_ARTIFACTS,
        history_retention_days=180,
        notification_mode=NotificationMode.NEVER,
        notification_channels=(),
    ),
    SuitePolicy(
        key="nightly",
        metadata_retention_days=90,
        detailed_artifact_retention_days=14,
        failure_artifact_types=_NON_SENSITIVE_FAILURE_ARTIFACTS,
        history_retention_days=180,
        notification_mode=NotificationMode.ON_FAILURE,
        notification_channels=(PROJECT_ALERTS_CHANNEL,),
    ),
    SuitePolicy(
        key="quarantine",
        metadata_retention_days=90,
        detailed_artifact_retention_days=14,
        failure_artifact_types=_NON_SENSITIVE_FAILURE_ARTIFACTS,
        history_retention_days=180,
        notification_mode=NotificationMode.NEVER,
        notification_channels=(),
    ),
    SuitePolicy(
        key="diagnostic",
        metadata_retention_days=30,
        detailed_artifact_retention_days=7,
        failure_artifact_types=_NON_SENSITIVE_FAILURE_ARTIFACTS,
        history_retention_days=None,
        notification_mode=NotificationMode.NEVER,
        notification_channels=(),
    ),
    SuitePolicy(
        key="scheduled_registration",
        metadata_retention_days=90,
        detailed_artifact_retention_days=14,
        failure_artifact_types=_NO_ARTIFACTS,
        history_retention_days=180,
        notification_mode=NotificationMode.ON_FAILURE,
        notification_channels=(PROJECT_ALERTS_CHANNEL,),
    ),
    # Failure artifacts apply to the `critical` job only; the `order_confirmation` job keeps
    # only a safe text summary (R-ART-01, R-ART-02).
    SuitePolicy(
        key="pre_submission",
        metadata_retention_days=180,
        detailed_artifact_retention_days=30,
        failure_artifact_types=_NON_SENSITIVE_FAILURE_ARTIFACTS,
        history_retention_days=180,
        notification_mode=NotificationMode.ALWAYS,
        notification_channels=(PROJECT_ALERTS_CHANNEL, STAKEHOLDERS_CHANNEL),
    ),
)

POLICIES: Final[Mapping[str, SuitePolicy]] = MappingProxyType(
    {policy.key: policy for policy in _POLICIES}
)


def get_policy(suite: str) -> SuitePolicy:
    try:
        return POLICIES[suite]
    except KeyError:
        allowed = ", ".join(POLICIES)
        raise ValueError(f"Unknown suite {suite!r}; allowed values: {allowed}") from None
