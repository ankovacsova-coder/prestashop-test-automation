# PrestaShop TESENA test automation

UI (Playwright for Python) and read-only Webservice API tests for the
[PrestaShop TESENA](https://prestashop.tesena.com/) training store.
The binding specification is [`docs/test-automation-strategy-prestashop.md`](docs/test-automation-strategy-prestashop.md);
rules for contributors and AI agents are in [`AGENTS.md`](AGENTS.md).

> Status: stage 9 – Webservice client, API and UI tests, reporting and artifact policy, the
> CI workflow `.github/workflows/tests.yml`, and the Allure Report 3 dashboard on GitHub Pages.
> Not yet implemented parts of the strategy are listed under [Deferred](#deferred).

## Project structure

The architecture and all binding rules are in the strategy (chapters 4–6); folders follow its
target tree (4.1) and are added only on first use.

| Folder | Content |
| --- | --- |
| `tests/ui`, `tests/api`, `tests/unit` | Scenarios with business assertions and markers; unit tests of helper scripts and data schemas |
| `pages/`, `pages/components/` | Page objects: locators and actions only (no `expect`, test data or fixed waits) |
| `flows/` | `CheckoutFlow` (journey to order review, never confirms an order) |
| `fixtures/` | Browser context, locale, `product_in_stock`, `clean_cart`, `guest_checkout`, artifact fixtures (registered in `conftest.py`) |
| `clients/` | `PrestaShopWebserviceClient`, the only layer talking to `/api/` (R-API) |
| `data/`, `data/schemas/` | Recorded baseline (R-PRE-03) and its JSON Schemas |
| `factories/` | Fictitious guest addresses (`example.com`) |
| `config/` | `environments.py`, `settings.py`, `reporting_policy.py` (R-REP-01) |
| `scripts/` | Infra retry wrapper, leak gate, sanitization, dashboard build and checks |
| `support/`, `i18n/` | Technical helpers (money, run metadata, redaction); expected localisation texts |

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
```

Regression suites (serial) cover the guest checkout up to order review, localisation and
negative checkout scenarios. A guest checkout stores a guest record (fictitious `example.com`
data, unique email per test); no order is ever confirmed and no account is created (R-STATE):

```powershell
pytest -m "regression and not smoke" tests/ui
```

### Suites and markers

Every test has exactly one area marker, one priority marker and one suite marker (4.4); all are
registered in `pytest.ini` and enforced with `--strict-markers`.

| Kind | Markers |
| --- | --- |
| Area | `catalog`, `cart`, `checkout`, `login`, `registration`, `account`, `order_confirmation`, `localization`, `api` |
| Priority | `p1` (critical), `p2` (high) |
| Suite | `smoke`, `regression`; `quarantine` in addition for a quarantined test (R-RETRY-05) |

| Suite (policy key) | Selection used by the CI workflow |
| --- | --- |
| `pr_smoke` | `-m "smoke and not quarantine"` – `/api/` availability, products schema, approved product/variant/stock, and the UI cart journey |
| `nightly` | API: `-m "api and (smoke or regression) and not quarantine"` (max 4 workers); UI: `-m "(smoke or regression) and not quarantine and not registration and not order_confirmation"` |
| `quarantine` | `-m quarantine` |
| `diagnostic` | `-m "(<input>) and not registration and not order_confirmation"`; the input is validated first |
| `pre_submission` | `critical` job: `-m "p1 and not quarantine and not registration and not order_confirmation"` |

### Coverage of the chapter 3 risks

| Risk area | Automated | Not covered by automation yet |
| --- | --- | --- |
| Purchase flow and cart | UI cart smoke; API product/variant/stock | – |
| Price, language and currency | UI price format per locale and currency, critical texts; API currencies | – |
| Checkout, payment and consents | Guest checkout to order review, shipping/payment baseline, negative scenarios | Order confirmation (R-STATE-03) |
| Catalogue, search and images | UI search and image loading; API categories and products | – |
| Registration, sign-in, address validation | Guest address validation (postcode, state, required fields, consents) | Registration (R-STATE-02), sign-in with the dedicated account |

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
| `pr_smoke` | pull request from this repository, manual | `-m "smoke and not quarantine"` (required check) |
| `nightly-api` | cron 01:00 UTC, manual | API smoke + regression, max 4 workers |
| `nightly-ui` | cron 01:00 UTC, manual | UI smoke + regression, serial, no state-changing tests |
| `quarantine` | after both nightly jobs, manual | `-m quarantine`, visible separate job |
| `diagnostic` | manual (`suite` = `diagnostic`) | validated marker expression and browser; `registration` and `order_confirmation` always excluded |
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

**Current data state (not yet met).** At the time of stage 9 the dashboard holds one `nightly`
run and no `pr_smoke` run, so *PR smoke feedback time* has no data yet and only *Test stability*
is populated. Both the feedback-time metric and the required history of at least five runs fill
automatically – no manual upload – from `pr_smoke` runs (pull requests from branches of this
repository or a manual `workflow_dispatch` with `suite` = `pr_smoke`) and from the nightly cron
runs (01:00 UTC).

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

## Deferred

Parts of the strategy that are not implemented yet (4.6 increments 7 and the R-STATE-03 part of
increment 4, R-EVID, R-REP-04/05, 6.5). Until they exist, the related chapter 3 risks are
reported as not covered by automation (see the coverage table above).

- **Registration (R-STATE-02):** `test_registration.py`, `RegistrationPage`,
  `customer_factory.py`, the `registration_enabled` fixture and the weekly
  `scheduled_registration` job (`cron: '0 6 * * 1'`, concurrency `prestashop-registration`).
- **Sign-in with the dedicated account:** `LoginPage` and the `logged_in_customer` fixture
  (R-PAR-03).
- **Order confirmation (R-STATE-03):** `test_order_confirmation.py`, the
  `order_confirmation_enabled` fixture and the `order_confirmation` job of `pre_submission`
  (`confirm_order=true`).
- **Pre-submission evaluation (6.5):** scenarios changed since the last successful
  `pre_submission` run, `scripts/evaluate_pre_submission.py`, and the Product Owner summary at
  `pre-submission/latest.html` on GitHub Pages (not published yet).
- **Notifications (R-REP-04, R-REP-05):** the `notify` job and the optional webhook secrets.
- **Triage evidence (R-EVID-01, R-EVID-04):** `.github/workflows/record-triage.yml`,
  `scripts/record_triage.py` and the `evidence` branch; the triage-based dashboard metrics show
  *no triage data yet* until then.
- **Maintenance evidence (R-EVID-02):** `scripts/record_maintenance.py`,
  `data/maintenance-records.jsonl` and `.github/pull_request_template.md`.
- **`CartFlow` and `support/cleanup.py`:** added only when they have a concrete use (4.1;
  `CartFlow` on the second real use, 4.4).
- **Dashboard data (6.1):** the ≥ 5-run history and the PR smoke feedback-time metric are
  operational and fill from future runs (see *Current data state*).
