# PrestaShop TESENA test automation

UI (Playwright for Python) and read-only Webservice API tests for the
[PrestaShop TESENA](https://prestashop.tesena.com/) training store.
The binding specification is [`docs/test-automation-strategy-prestashop.md`](docs/test-automation-strategy-prestashop.md);
rules for contributors and AI agents are in [`AGENTS.md`](AGENTS.md).

> Status: stage 7 – Webservice client, API and UI tests, reporting and artifact policy, the
> CI workflow `.github/workflows/tests.yml`, and the Allure Report 3 dashboard on GitHub Pages.
> Deferred: the registration and order-confirmation jobs, notifications (`notify`), triage
> records (`record-triage`), and `evaluate_pre_submission`.

## Prerequisites

- Python 3.14 (`requires-python = ">=3.14,<3.15"` in `pyproject.toml`; CI resolves the same version).
- Node.js (version in `.nvmrc`) – only for the local Allure dashboard preview (section 6.1).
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
| `publish-dashboard` | after the test jobs (not for `diagnostic`, not for fork PRs) | sanitize, generate, check, publish to `gh-pages` |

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
`setup-python` v7.1.0, `upload-artifact` v7.0.2, `download-artifact` v8.0.2, `setup-node`
v7.2.0); update the SHA and the comment together.

- [ ] **Repository secrets** (Settings → Secrets and variables → Actions → *Repository secrets*):
  `PRESTASHOP_READ_API_KEY`, `STANDARD_CUSTOMER_EMAIL`, `STANDARD_CUSTOMER_PASSWORD`.
  Use values for the training store only. No GitHub environment is used (section 5.2);
  do not create secrets in an environment and do not add variables with secret values.
- [ ] **Actions enabled** for the repository (Settings → Actions → General → Allow all
  actions, or allow `actions/*` at least: `checkout`, `setup-python`, `upload-artifact`,
  `download-artifact`, `setup-node`).
- [ ] **Fork pull request workflows**: require approval for all outside collaborators, and
  keep *Send secrets and variables to workflows from fork pull requests* **off**.
- [ ] **Workflow permissions**: *Read repository contents and packages permissions*; leave
  *Allow GitHub Actions to create and approve pull requests* **off**. Only `publish-dashboard`
  requests `contents: write` in the workflow; do not raise the default.
- [ ] **Artifact and log retention**: leave at or above the longest retention in
  `config/reporting_policy.py` (the workflow sets `retention-days` per artifact).
- [ ] **Scheduled runs**: GitHub disables the cron after 60 days without repository activity;
  re-enable it in the Actions tab if it happens.
- [ ] **Ruleset on `main`** (only after 5 consecutive green nightly runs, section 4.7):
  require status checks `test-code-checks` and `pr_smoke`, 0 required approvals, block force
  pushes and deletion. Target `main` only: `publish-dashboard` force-pushes `gh-pages`.
- [ ] **Pages** (after the first successful `publish-dashboard` run has created `gh-pages`):
  Settings → Pages → *Deploy from a branch*, branch `gh-pages`, folder `/ (root)`.
- [ ] **Webhooks, notification secrets**: not needed yet (notifications are deferred).
- [ ] **After the first run**: open the run, confirm the job summary lists the artifacts link
  and the three `…-<job>` artifacts have the expected retention.

## Allure dashboard (Stage 7)

Dashboard: <https://ankovacsova-coder.github.io/prestashop-test-automation/>

**Where the data comes from.** `publish-dashboard` runs after the test jobs (also when they
fail, but not when the run is cancelled), never for the `diagnostic` suite and never for fork
pull requests. It downloads the `raw-allure-results-<job>` and `junit-metadata-<job>`
artifacts, sanitizes each job separately with `scripts/sanitize_allure_results.py` (allowlist,
fail closed), merges the results per suite, restores `dashboard-history/<suite>/` from
`gh-pages` (R-REP-03; the branch is created on the first run), runs `allure generate`
(version pinned exactly in `package.json`/`package-lock.json`, configuration in
`allurerc.mjs`), removes the analytics tag, prunes the history to the retention in
`config/reporting_policy.py` (`scripts/prune_allure_history.py`), builds
`dashboard-metrics.json` and `metrics.html` (`scripts/build_dashboard_metrics.py`), and runs
`scripts/check_published_report.py` as the last step before publication. Only the R-REP-02
content is pushed: `index.html`, `metrics.html`, `dashboard-metrics.json`, `reports/<suite>/`,
`dashboard-history/<suite>/` and `.nojekyll`.

**Metrics (6.3).** *PR smoke feedback time* comes from `run-metadata.json` (start of the
`pr_smoke` job to the end of pytest; runner queue time is not included) against the 10-minute
target and the 15-minute job timeout. *Test stability* lists, per stable test ID (the Allure
history key) and its readable test name (`fullName`, else `name`, HTML-escaped), the statuses,
retries and status changes from the Allure history. Metrics that need triage records show
*no triage data yet* until `record-triage` exists; no values are invented.

**Who has access and why public publishing is acceptable.** The repository and its Pages site
are public, so anyone with the URL can read the dashboard; an unguessable URL is not access
control. This is acceptable because only sanitized aggregates are published (R-ART-09,
R-REP-02): test names, statuses, durations, retry counts, markers, the commit SHA and the CI
run link. No attachments, error messages, stack traces, request/response data, screenshots,
URLs with query strings, credentials or personal data are published. Failure details stay in
the restricted, short-lived workflow artifacts that only repository collaborators can download.
`check_published_report.py` fails the job (and nothing is pushed) on any CI secret value,
personal data pattern, forbidden file, unexpected binary, or analytics snippet.

Allure 3 adds a Google Analytics tag to every generated `index.html`; it is removed by
`scripts/strip_report_analytics.py` right after generation, and the check fails if any
`googletagmanager`/`gtag(` remains. `allure generate` runs with an empty environment so that
Allure does not collect branch names, run URLs or git history into the public report.

Publication is serialized (`concurrency: gh-pages`, never cancelled) and pushes with
`--force-with-lease`; if `gh-pages` changed in between, the push is rejected and the job fails
visibly without a retry – rerun the job.

**Known deviation – npm audit.** `npm audit` reports moderate advisories for `glob` and
`minimatch`, pulled in transitively by `allure` 3.33.0 (`@allurereport/core`, `@allurereport/ci`).
They are accepted without a downgrade or an `overrides` entry: the packages are used only at
build time by `allure generate` on sanitized input, and they are not shipped in the published
static site (`check_published_report.py` allows only the vendored report assets). Re-check
when `allure` is updated.

Local preview (Node.js from `.nvmrc`; uses sanitized results only):

```powershell
python -m scripts.sanitize_allure_results --input allure-results
npm ci
npx allure generate allure-dashboard-results --clean
npx allure open
```

The local report is written to `allure-report/reports/local/` (git-ignored); `npx allure open`
serves it (add `--host 127.0.0.1` to keep the server local to your machine).
