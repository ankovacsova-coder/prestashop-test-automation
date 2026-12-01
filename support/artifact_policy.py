"""Artifact policy decisions (R-ART-01, R-ART-03, R-ART-04, R-ART-09).

Suite keys and permitted artifact types come only from `config.reporting_policy` (R-REP-01).
"""

import fnmatch
import re
from collections.abc import Iterable, Mapping
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlsplit

from config.reporting_policy import POLICIES, ArtifactType
from config.settings import (
    FORBIDDEN_ARTIFACT_PATTERNS,
    NON_SENSITIVE_MARKERS,
    SENSITIVE_MARKERS,
    TEST_SUITE_VAR,
)

# Pages that can show a signed-in user or personal data; never recorded (R-ART-09).
_PRIVATE_PATH_PARTS = frozenset(
    {
        "login",
        "authentication",
        "my-account",
        "identity",
        "address",
        "addresses",
        "order",
        "order-confirmation",
        "order-detail",
        "history",
        "registration",
        "password-recovery",
        "guest-tracking",
        "discount",
        "module",
    }
)


class ArtifactMode(StrEnum):
    NONE = "none"
    SENSITIVE = "sensitive"
    NON_SENSITIVE = "non_sensitive"


def artifact_mode(marker_names: Iterable[str]) -> ArtifactMode:
    """Any sensitive marker wins over `catalog`/`cart` (R-ART-01)."""
    names = set(marker_names)
    if names & SENSITIVE_MARKERS:
        return ArtifactMode.SENSITIVE
    if names & NON_SENSITIVE_MARKERS:
        return ArtifactMode.NON_SENSITIVE
    return ArtifactMode.NONE


def current_suite(environ: Mapping[str, str]) -> str | None:
    """Suite key from `TEST_SUITE`, only when it is a reporting-policy key."""
    suite = environ.get(TEST_SUITE_VAR, "").strip()
    return suite if suite in POLICIES else None


def allowed_failure_artifacts(suite: str | None) -> frozenset[ArtifactType]:
    """Artifact types a failed non-sensitive test may keep; empty when suite is unset/unknown."""
    if suite is None or suite not in POLICIES:
        return frozenset()
    return POLICIES[suite].failure_artifact_types


def is_public_url(url: str) -> bool:
    """False for pages that may contain a signed-in user or personal data."""
    parts = [part for part in urlsplit(url).path.lower().split("/") if part]
    return not any(part in _PRIVATE_PATH_PARTS for part in parts)


def is_forbidden_artifact(path: Path) -> bool:
    name = path.name.lower()
    return any(fnmatch.fnmatch(name, pattern) for pattern in FORBIDDEN_ARTIFACT_PATTERNS)


def forbidden_artifact_files(root: Path) -> list[Path]:
    if not root.exists():
        return []
    return sorted(p for p in root.rglob("*") if p.is_file() and is_forbidden_artifact(p))


def purge_forbidden_artifacts(root: Path) -> list[Path]:
    """Delete trace archives, HAR files, and storage state below `root` (R-ART-04, R-ART-07)."""
    removed = forbidden_artifact_files(root)
    for path in removed:
        path.unlink(missing_ok=True)
    return removed


def artifact_slug(nodeid: str) -> str:
    """Filesystem-safe folder name derived from a test id."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", nodeid).strip("-")
    return slug[:120] or "test"
