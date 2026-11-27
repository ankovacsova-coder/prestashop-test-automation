import configparser
import os
from pathlib import Path

import pytest

from config import reporting_policy as rp
from config import settings as cfg
from config.environments import TRAINING
from config.settings import ConfigurationError, Secret

PYTEST_INI = cfg.PROJECT_ROOT / "pytest.ini"

AREA_MARKERS = {
    "catalog",
    "cart",
    "checkout",
    "login",
    "registration",
    "account",
    "order_confirmation",
    "localization",
    "api",
}
PRIORITY_MARKERS = {"p1", "p2"}
SUITE_MARKERS = {"smoke", "regression", "quarantine"}


def _pytest_ini() -> configparser.SectionProxy:
    parser = configparser.ConfigParser()
    parser.read(PYTEST_INI, encoding="utf-8")
    return parser["pytest"]


# --- TEST_ENV and settings -------------------------------------------------


@pytest.mark.parametrize("environ", [{}, {"TEST_ENV": ""}, {"TEST_ENV": "   "}])
def test_missing_test_env_raises_error_naming_variable(environ: dict[str, str]) -> None:
    with pytest.raises(ConfigurationError, match="TEST_ENV") as excinfo:
        cfg.load_settings(environ)
    assert excinfo.value.variable == "TEST_ENV"


@pytest.mark.parametrize("value", ["production", "Training", "https://example.com/"])
def test_test_env_rejects_anything_but_training(value: str) -> None:
    with pytest.raises(ConfigurationError, match="allowed values: training") as excinfo:
        cfg.load_settings({"TEST_ENV": value})
    assert excinfo.value.variable == "TEST_ENV"


def test_training_resolves_to_predefined_urls() -> None:
    settings = cfg.load_settings({"TEST_ENV": "training"})

    assert settings.environment is TRAINING
    assert settings.base_url == "https://prestashop.tesena.com/"
    assert settings.api_url == "https://prestashop.tesena.com/api/"


# --- .env loading -----------------------------------------------------------


def test_real_environment_variable_takes_precedence_over_dotenv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("TEST_ENV=from-dotenv\nPS_UNIT_DOTENV_ONLY=loaded\n", encoding="utf-8")
    monkeypatch.setenv("TEST_ENV", "training")
    monkeypatch.setenv("PS_UNIT_DOTENV_ONLY", "placeholder")
    monkeypatch.delenv("PS_UNIT_DOTENV_ONLY")

    cfg.load_env_file(dotenv)

    assert os.environ["TEST_ENV"] == "training"
    assert os.environ["PS_UNIT_DOTENV_ONLY"] == "loaded"


def test_missing_dotenv_file_is_not_an_error(tmp_path: Path) -> None:
    cfg.load_env_file(tmp_path / "does-not-exist.env")


# --- secrets ----------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(cfg.SECRET_VARIABLES))
def test_missing_secret_raises_error_naming_variable(name: str) -> None:
    with pytest.raises(ConfigurationError, match=name) as excinfo:
        cfg.require_secret(name, {})
    assert excinfo.value.variable == name


def test_unknown_secret_name_is_rejected() -> None:
    with pytest.raises(ValueError, match="not a known secret"):
        cfg.require_secret("TEST_ENV", {"TEST_ENV": "training"})


def test_secret_value_is_never_shown_by_repr_or_str() -> None:
    secret = cfg.require_secret(
        cfg.PRESTASHOP_READ_API_KEY_VAR, {cfg.PRESTASHOP_READ_API_KEY_VAR: "s3cr3t-value"}
    )

    assert secret.reveal() == "s3cr3t-value"
    for rendered in (repr(secret), str(secret), f"{secret}", repr([secret])):
        assert "s3cr3t-value" not in rendered
        assert "[REDACTED]" in rendered


def test_secret_has_no_instance_dict() -> None:
    assert not hasattr(Secret("x"), "__dict__")


def test_env_example_lists_variable_names_without_values() -> None:
    lines = (cfg.PROJECT_ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    entries = [line for line in lines if line.strip() and not line.lstrip().startswith("#")]

    names = {entry.split("=", 1)[0] for entry in entries}
    assert names == {cfg.TEST_ENV_VAR, *cfg.SECRET_VARIABLES}
    assert all(entry.endswith("=") for entry in entries)


# --- settings constants (4.7) -----------------------------------------------


def test_timeouts_match_technical_baseline() -> None:
    assert cfg.EXPECT_TIMEOUT_MS == 10_000
    assert cfg.NAVIGATION_TIMEOUT_MS == 30_000
    assert cfg.TEST_TIMEOUT_S == 120
    assert dict(cfg.JOB_TIMEOUT_MINUTES) == {
        "test_code_checks": 10,
        "pr_smoke": 15,
        "nightly": 45,
        "pre_submission": 30,
        "scheduled_registration": 15,
    }


def test_browser_viewport_and_load_limits() -> None:
    assert cfg.DEFAULT_BROWSER == "chromium"
    assert (cfg.VIEWPORT_WIDTH, cfg.VIEWPORT_HEIGHT) == (1280, 720)
    assert cfg.API_MAX_PARALLEL_REQUESTS == 4


def test_recording_artifacts_are_globally_off() -> None:
    assert cfg.RECORDING_ARTIFACTS_ENABLED is False


def test_registration_email_uses_reserved_domain() -> None:
    assert cfg.REGISTRATION_EMAIL_DOMAIN == "example.com"
    assert cfg.REGISTRATION_EMAIL_PREFIX == "ps-reg"


# --- pytest.ini consistency -------------------------------------------------


def test_pytest_ini_registers_exactly_the_team_markers() -> None:
    markers = {
        line.split(":", 1)[0].strip()
        for line in _pytest_ini()["markers"].splitlines()
        if line.strip()
    }
    assert markers == AREA_MARKERS | PRIORITY_MARKERS | SUITE_MARKERS


def test_pytest_ini_timeout_matches_settings() -> None:
    assert int(_pytest_ini()["timeout"]) == cfg.TEST_TIMEOUT_S


def test_pytest_ini_disables_recording_and_retry_and_pins_no_browser() -> None:
    addopts = _pytest_ini()["addopts"].split()

    for option in ("--strict-markers", "--screenshot=off", "--video=off", "--tracing=off"):
        assert option in addopts
    assert not any(opt.startswith(("--browser", "--reruns")) for opt in addopts)


# --- reporting policy (6.2, R-REP-01) ---------------------------------------


def test_policy_defines_exactly_the_suite_keys() -> None:
    assert set(rp.POLICIES) == {
        "pr_smoke",
        "nightly",
        "quarantine",
        "diagnostic",
        "scheduled_registration",
        "pre_submission",
    }
    assert all(key == policy.key for key, policy in rp.POLICIES.items())


@pytest.mark.parametrize(
    ("suite", "metadata", "detailed", "history", "mode", "channels"),
    [
        ("pr_smoke", 30, 7, 180, "never", ()),
        ("nightly", 90, 14, 180, "on_failure", ("project-private-test-alerts",)),
        ("quarantine", 90, 14, 180, "never", ()),
        ("diagnostic", 30, 7, None, "never", ()),
        ("scheduled_registration", 90, 14, 180, "on_failure", ("project-private-test-alerts",)),
        (
            "pre_submission",
            180,
            30,
            180,
            "always",
            ("project-private-test-alerts", "eshop-stakeholders"),
        ),
    ],
)
def test_policy_values_match_reporting_table(
    suite: str,
    metadata: int,
    detailed: int,
    history: int | None,
    mode: str,
    channels: tuple[str, ...],
) -> None:
    policy = rp.get_policy(suite)

    assert policy.metadata_retention_days == metadata
    assert policy.detailed_artifact_retention_days == detailed
    assert policy.history_retention_days == history
    assert policy.notification_mode == mode
    assert policy.notification_channels == channels


def test_scheduled_registration_keeps_only_safe_text_summary() -> None:
    assert rp.get_policy("scheduled_registration").failure_artifact_types == frozenset()


def test_trace_is_never_a_permitted_artifact() -> None:
    assert "trace" not in {artifact.value for artifact in rp.ArtifactType}
    for policy in rp.POLICIES.values():
        assert all("trace" not in artifact for artifact in policy.failure_artifact_types)


def test_unknown_suite_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown suite"):
        rp.get_policy("smoke")
