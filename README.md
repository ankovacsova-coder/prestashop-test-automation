# PrestaShop TESENA test automation

UI (Playwright for Python) and read-only Webservice API tests for the
[PrestaShop TESENA](https://prestashop.tesena.com/) training store.
The binding specification is [`docs/test-automation-strategy-prestashop.md`](docs/test-automation-strategy-prestashop.md);
rules for contributors and AI agents are in [`AGENTS.md`](AGENTS.md).

> Status: stage 6 – Webservice client, API and UI tests, reporting and artifact policy, and the
> CI workflow `.github/workflows/tests.yml`. The Allure dashboard (`publish-dashboard`), the
> registration and order-confirmation jobs, notifications, and triage workflows are not
> implemented yet.

## Prerequisites

- Python 3.14 (`requires-python = ">=3.14,<3.15"` in `pyproject.toml`; CI resolves the same version).
- Node.js LTS – only for the local Allure dashboard preview (added in a later stage, section 6.1).
  Running tests does not need Node.js.

## Install

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m playwright install chromium
```

## Configure

Copy `.env.example` to `.env` and fill in the values locally. `.env` is never committed;
CI uses repository secrets. Real environment variables take precedence over `.env`.

| Variable | Needed by |
| --- | --- |
| `TEST_ENV` | Every UI/API test; the only allowed value is `training` |
| `PRESTASHOP_READ_API_KEY` | API tests and API-based fixtures |
| `STANDARD_CUSTOMER_EMAIL`, `STANDARD_CUSTOMER_PASSWORD` | Tests that sign in with the dedicated account |

Variables are checked lazily: a test run stops with an error naming the missing variable
only when a fixture needs it. Unit tests and `pytest --collect-only` need no variables.

## Run

```powershell
ruff check .
ruff format --check .
mypy
pytest tests/unit
pytest --collect-only -q
```

Read-only API tests (need `TEST_ENV` and `PRESTASHOP_READ_API_KEY`). Parallel runs use
`min(vCPU, 4)` workers, so at most 4 requests hit the shared instance at once (R-PAR-02):

```powershell
pytest tests/api -n auto --maxprocesses 4
```

UI smoke test (Chromium, 1280x720, serial; needs `TEST_ENV` and the read API key for the
`product_in_stock` precondition check). Page objects live in `pages/` and only return locators
and perform actions; assertions stay in the tests:

```powershell
pytest -m smoke tests/ui
``` suites (serial) cover the guest checkout up to order review, localisation and
negative checkout scenarios. A guest checkout stores a guest record (fictitious `example.com`
data, unique email per test); no order is ever confirmed and no account is created (R-STATE):

```powershell
pytest -m "regression and not smoke" tests/ui
```

Only the client in `clients/prestashop_webservice_client.py` talks to `/api/`; it sends GET
requests only and never logs the key or response bodies (R-API, R-ART-05). Reference data lives
in `data/` and is validated against `data/schemas/` by `tests/unit/test_data_schemas.py`.

Each pytest run writes `test-results/junit.xml`, `test-results/report.html`, and raw
`allure-results/` (all git-ignored). Recording artifacts (screenshot, video, trace) are off
by default (R-ART-01).

Artifact policy (Stage 5): tests with `catalog`/`cart` markers (and no sensitive marker) get
`non_sensitive_failure_artifacts`; they keep screenshot, redacted DOM, filtered console/network
logs and video only for a failed test, only for the types the reporting policy of `TEST_SUITE`
allows, and only for public pages. Sensitive markers get `sensitive_artifacts_disabled`.
Traces are never enabled, retained, or uploaded (R-ART-04). At the end of a run the raw reports
are redacted, `run-metadata.json` is written, and
`python -m scripts.sanitize_allure_results --input allure-results` builds the allowlisted
`allure-dashboard-results/` (fail closed: any problem exits non-zero and writes nothing).

## CI workflow (Stage 6)

One workflow, `.github/workflows/tests.yml`, with default permissions `contents: read`, no
`pull_request_target`, and job timeouts from section 4.7. Secrets are passed only to the
steps that run tests (step-level `env`); retention values come from `config/reporting_policy.py`.

| Job | Trigger | Content |
| --- | --- | --- |
| `test-code-checks` | pull request, push to `main` | ruff, ruff format, mypy, pip-audit, collect-only, unit tests |
| `pr_smoke` | pull request from this repository, manual | `-m smoke` (required check) |
| `nightly-api` | cron 01:00 UTC, manual | API smoke + regression, max 4 workers |
| `nightly-ui` | cron 01:00 UTC, manual | UI smoke + regression, serial, no state-changing tests |
| `quarantine` | after both nightly jobs, manual | `-m quarantine`, visible separate job |
| `diagnostic` | manual (`suite` = `diagnostic`) | validated marker expression and browser |
| `pre_submission-critical` | manual (`suite` = `pre_submission`) | all `p1`, serial |

Test jobs run pytest through `scripts/run_pytest_with_infra_retry.py` (one retry only for a
preflight-confirmed infrastructure failure, R-RETRY-02). Before any upload,
`scripts/check_run_outputs.py` scans results for secrets, personal data and forbidden files;
if it fails, nothing is uploaded. Local use:

```powershell
python -m scripts.export_reporting_policy --suite nightly
python -m scripts.check_run_outputs
python -m scripts.check_marker_expression   # reads MARKER_EXPRESSION and BROWSER
```

### GitHub manual configuration checklist

Done only by the repository owner on github.com; nothing here is automated.

Actions in the workflow are pinned by full commit SHA with a version comment (`checkout` v7.0.1,
`setup-python` v7.1.0, `upload-artifact` v7.0.2); update the SHA and the comment together.

- [ ] **Repository secrets** (Settings → Secrets and variables → Actions → *Repository secrets*):
  `PRESTASHOP_READ_API_KEY`, `STANDARD_CUSTOMER_EMAIL`, `STANDARD_CUSTOMER_PASSWORD`.
  Use values for the training store only. No GitHub environment is used (section 5.2);
  do not create secrets in an environment and do not add variables with secret values.
- [ ] **Actions enabled** for the repository (Settings → Actions → General → Allow all
  actions, or allow `actions/*` at least: `checkout`, `setup-python`, `upload-artifact`).
- [ ] **Fork pull request workflows**: require approval for all outside collaborators, and
  keep *Send secrets and variables to workflows from fork pull requests* **off**.
- [ ] **Workflow permissions**: *Read repository contents and packages permissions*; leave
  *Allow GitHub Actions to create and approve pull requests* **off**.
- [ ] **Artifact and log retention**: leave at or above the longest retention in
  `config/reporting_policy.py` (the workflow sets `retention-days` per artifact).
- [ ] **Scheduled runs**: GitHub disables the cron after 60 days without repository activity;
  re-enable it in the Actions tab if it happens.
- [ ] **Ruleset on `main`** (only after 5 consecutive green nightly runs, section 4.7):
  require status checks `test-code-checks` and `pr_smoke`, 0 required approvals, block force
  pushes and deletion.
- [ ] **Pages, webhooks, notification secrets**: not needed yet (`publish-dashboard` and
  notifications are later stages).
- [ ] **After the first run**: open the run, confirm the job summary lists the artifacts link
  and the three `…-<job>` artifacts have the expected retention.
