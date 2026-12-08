# PrestaShop TESENA test automation

UI (Playwright for Python) and read-only Webservice API tests for the
[PrestaShop TESENA](https://prestashop.tesena.com/) training store.
The binding specification is [`docs/test-automation-strategy-prestashop.md`](docs/test-automation-strategy-prestashop.md);
rules for contributors and AI agents are in [`AGENTS.md`](AGENTS.md).

> Status: stages 1–9 – Webservice client, API and UI tests, guarded registration (8a) and order
> confirmation (8b), reporting and artifact policy, the CI workflow `.github/workflows/tests.yml`,
> and the Allure Report 3 dashboard on GitHub Pages.
> Not yet implemented parts of the strategy are listed under [Deferred](#deferred).

## Quick start

> **Python 3.14 is the only supported version** (`>=3.14,<3.15`). Install it first if
> `py -3.14 --version` (Windows) or `python3.14 --version` (Linux/macOS) fails.

1. Without credentials – static checks, unit tests and test collection (no `.env` needed;
   installation needs network access):

   ```powershell
   py -3.14 -m venv .venv                # Linux/macOS: python3.14 -m venv .venv
   .\.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
   python -m pip install -e ".[dev]"
   ruff check . ; ruff format --check . ; mypy
   pytest tests/unit
   pytest --collect-only -q
   ```

2. With credentials in `.env` (see [Configure](#configure)) – API and UI tests. `TEST_ENV=training`
   is not a secret; set it in `.env` or as an environment variable:

   ```powershell
   $env:TEST_ENV = "training"              # Linux/macOS: export TEST_ENV=training
   python -m playwright install chromium   # Linux: python -m playwright install --with-deps chromium
   pytest tests/api -n auto --maxprocesses 4
   pytest -m smoke tests/ui
   ```

UI tests run against the shared public training store and can be slow from a local machine
(see [Local UI runs](#local-ui-runs)). CI is the reference run; the registration and
order-confirmation tests never run locally (they are deselected outside their CI jobs).

Credentials are not part of the repository; without them use step 1 and see the CI runs and
the [dashboard](#allure-dashboard).

## Project structure

The architecture and all binding rules are in the strategy (chapters 4–6); folders follow its
target tree (4.1) and are added only on first use.

| Folder | Content |
| --- | --- |
| `tests/ui`, `tests/api`, `tests/unit` | Scenarios with business assertions and markers; unit tests of helper scripts and data schemas |
| `pages/`, `pages/components/` | Page objects: locators and actions only (no `expect`, test data or fixed waits) |
| `flows/` | `CheckoutFlow` (journey to order review for a guest or the signed-in dedicated account; never confirms an order) |
| `fixtures/` | Browser context, locale, `product_in_stock`, `clean_cart`, `guest_checkout`, `registration_enabled`, `registration_customer`, `dedicated_customer`, `logged_in_customer`, `order_confirmation_enabled`, artifact fixtures (registered in `conftest.py`) |
| `clients/` | `PrestaShopWebserviceClient`, the only layer talking to `/api/` (R-API) |
| `data/`, `data/schemas/` | Recorded baseline (R-PRE-03) and its JSON Schemas |
| `factories/` | Fictitious guest addresses and registration customers (`example.com`) |
| `config/` | `environments.py`, `settings.py`, `reporting_policy.py` (R-REP-01) |
| `scripts/` | Infra retry wrapper, leak gate, sanitization, dashboard build and checks |
| `support/`, `i18n/` | Technical helpers (money, run metadata, redaction); expected localisation texts |

## Prerequisites

- Python 3.14 – the only supported version (`requires-python = ">=3.14,<3.15"` in
  `pyproject.toml`; CI resolves the same version). Older or newer interpreters fail at install.
- Node.js (version in `.nvmrc`) – only for the local Allure dashboard preview (section 6.1).
  Running tests does not need Node.js.
- Manual test-data prerequisite (R-PRE): a Czech address saved on the dedicated account
  (`STANDARD_CUSTOMER_*`), used as both delivery and invoice address. The order-confirmation
  test only reads it and fails before confirmation if it is missing; it never creates or edits
  addresses.

## Install

Windows (PowerShell):

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m playwright install chromium
```

Linux/macOS (on Linux, `--with-deps` also installs the system libraries Chromium needs; it may
ask for `sudo`):

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m playwright install --with-deps chromium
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

### Local UI runs

The single-test timeout is 120 s (4.7, R-PAR-05, `pytest.ini`) and is sized for CI runners.
The training store is shared and can be much slower from a local machine: a local run of
`tests/ui/test_login.py` and `tests/ui/test_checkout.py` took about 32 minutes and passed only
with a raised timeout, while the guest checkout test timed out at 120 s. For local runs only,
override it on the command line; never change `pytest.ini` or `config/settings.py`:

```powershell
pytest -m "regression and not smoke" tests/ui --timeout=900
```

A timeout in a local run is not a test failure on its own; compare with the latest CI run
(nightly) before investigating.

### Suites and markers

Every test has exactly one area marker and one priority marker (4.4); tests outside the R-STATE
exceptions also have exactly one suite marker (`test_registration` has only `registration` and
`p2`, R-STATE-02; `test_order_confirmation` has only `order_confirmation` and `p1`, R-STATE-03).
All markers are registered in `pytest.ini` and enforced with `--strict-markers`.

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
| `pre_submission` | `critical` job: `-m "p1 and not quarantine and not registration and not order_confirmation"`; `order_confirmation` job (only with `confirm_order=true`): `-m order_confirmation`, one worker |
| `scheduled_registration` | `-m registration`, one worker, weekly cron only (R-STATE-02) |

**Registration guard (R-STATE-02, R-STATE-04).** `tests/ui/test_registration.py` is deselected
at collection and the `registration_enabled` fixture fails unless all conditions hold:
GitHub Actions, trigger `schedule` with cron `'0 6 * * 1'`, job and `TEST_SUITE`
`scheduled_registration`, marker expression exactly `registration`, no pytest-xdist, and
`REGISTRATION_LOCK=prestashop-registration` (mirrors the job's concurrency group, which GitHub
does not expose at runtime). Locally the test is therefore always deselected. The test
registers `ps-reg-<UTC date>-<run_id>@example.com` with a random password and birth date
`MM/DD/YYYY`, ticks only the mandatory consents (never newsletter or partner offers), and
verifies success through the UI and a sign-in – never through the webservice.

**Order-confirmation guard (R-STATE-03, R-STATE-04, R-PAR-03).**
`tests/ui/test_order_confirmation.py` is deselected at collection and the
`order_confirmation_enabled` fixture fails before any navigation unless all conditions hold:
GitHub Actions, trigger `workflow_dispatch`, the dispatch inputs `confirm_order` = `true` and
`suite` = `pre_submission` (read from the event payload `GITHUB_EVENT_PATH`, never from an
environment variable), job `order_confirmation`, marker expression exactly `order_confirmation`,
no pytest-xdist, and `ORDER_CONFIRMATION_LOCK=prestashop-dedicated-account` (mirrors the job's
concurrency group). Locally the test is therefore always deselected; never run it locally. The
test checks the approved product's stock through the read-only API (`min_stock` above the
ordered quantity, so the last item is never ordered), signs in with `logged_in_customer`, adds
the product, requires the saved Czech address (read-only; a fixed failure before confirmation if
it is missing), selects *My carrier* and the offline payment `ps_checkpayment`, accepts the
terms, asserts the visible order review (product, quantity, total, carriers, payment) and calls
`CheckoutPage.confirm_order()` exactly once. The confirmation page is checked by URL pattern and
element count/visibility only; the order reference, the post-confirmation URL and the page text
never reach a title, step, assertion message, log or summary. No retry, no Webservice write and
no `orders` endpoint. Scenario data: `cz-czk-en-reg` in `data/checkout-scenarios.json`
(`customer_type` `registered`, English UI, CZK); guest tests select only `guest` scenarios.

**`logged_in_customer`.** Signs in the dedicated account through `LoginPage` inside the sensitive
browser context, empties its server-side cart through the UI before and after the test (also
after a failure) and yields only the alias `dedicated-customer`; the email never appears in
titles, steps, parameters or logs. Credentials are read lazily (`require_secret`).

**Deviations from 4.2 (Stage 8b).** `CheckoutFlow.prepare_signed_in_order(scenario)` is a
separate method instead of a customer-type parameter of `prepare_order` (l. 294): the signed-in
journey starts at the saved address and shares only the shipping/payment steps.
`logged_in_customer` signs in through the UI and creates no `storage_state` (l. 318): with a
single signed-in test it saves nothing and would weaken the R-ART storage-state guard.

**Sign-in (deviation from the 4.1 tree).** The nightly sign-in with the dedicated account
(`STANDARD_CUSTOMER_*`) is a separate file, `tests/ui/test_login.py` (`login`, `p2`,
`regression`), not part of the 4.1 tree; it runs in `nightly-ui` and is reported only as
`dedicated-customer`. Both tests use `sensitive_artifacts_disabled` (no recording).

### Coverage of the chapter 3 risks

| Risk area | Automated | Not covered by automation yet |
| --- | --- | --- |
| Purchase flow and cart | UI cart smoke; API product/variant/stock | – |
| Price, language and currency | UI price format per locale and currency, critical texts; API currencies | – |
| Checkout, payment and consents | Guest checkout to order review, shipping/payment baseline, negative scenarios; one guarded order confirmation with the dedicated account and offline payment (`pre_submission` with `confirm_order=true`, R-STATE-03) | – |
| Catalogue, search and images | UI search and image loading; API categories and products | – |
| Registration, sign-in, address validation | Guest address validation (postcode, state, required fields, consents); weekly registration with UI and sign-in verification (R-STATE-02); nightly sign-in with the dedicated account | – |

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

## CI workflow

One workflow, `.github/workflows/tests.yml`, with default permissions `contents: read`, no
`pull_request_target`, and job timeouts from section 4.7. Secrets are passed only to the
steps that run tests (step-level `env`); retention values come from `config/reporting_policy.py`.

| Job | Trigger | Content |
| --- | --- | --- |
| `test-code-checks` | pull request, push to `main` | ruff, ruff format, mypy, pip-audit, collect-only, unit tests |
| `pr_smoke` | pull request from this repository, manual | `-m "smoke and not quarantine"` (required check) |
| `nightly-api` | cron `0 1 * * *` (01:00 UTC), manual | API smoke + regression, max 4 workers |
| `nightly-ui` | cron `0 1 * * *` (01:00 UTC), manual | UI smoke + regression (incl. dedicated-account sign-in), serial, no state-changing tests |
| `quarantine` | after both nightly jobs, manual | `-m quarantine`, visible separate job |
| `diagnostic` | manual (`suite` = `diagnostic`) | validated marker expression and browser; `registration` and `order_confirmation` always excluded |
| `pre_submission-critical` | manual (`suite` = `pre_submission`) | all `p1`, serial, concurrency `prestashop-dedicated-account` |
| `order_confirmation` | manual (`suite` = `pre_submission` and `confirm_order` = `true`), only after `pre_submission-critical` succeeded | `-m order_confirmation`, 1 worker, 15 min, concurrency `prestashop-dedicated-account`, no retry, safe text summary only, no failure artifacts (R-STATE-03..06) |
| `scheduled_registration` | cron `0 6 * * 1` (Monday 06:00 UTC) only; never manual, PR or push | `-m registration`, 1 worker, 15 min, concurrency `prestashop-registration`, no retry, no secrets, safe text summary only (R-STATE-05) |
| `publish-dashboard` | after the test jobs (not for `diagnostic`, not for fork PRs; also after `scheduled_registration`, and also when `order_confirmation` was skipped) | sanitize, merge per suite, generate, check, publish to `gh-pages` |

Each cron starts only its own jobs: `0 1 * * *` the nightly jobs, `quarantine` and the
publication; `0 6 * * 1` only `scheduled_registration` and its dashboard record (own
reporting-policy key, `reports/scheduled_registration/`). `scheduled_registration` calls pytest
directly (no infrastructure retry, R-STATE-04), writes only the run_id and a statement to the
job summary (an uncertain account state on any failure, R-STATE-05), and uploads no failure
artifacts.

**Order confirmation in `pre_submission`.** Start it manually: Actions → *tests* → *Run
workflow*, `suite` = `pre_submission`, tick `confirm_order` (default off). The `critical` job
runs first; `order_confirmation` starts only if it succeeded, so no order is created when a
critical test fails. Both jobs share the concurrency group `prestashop-dedicated-account`
(cancel-in-progress off); GitHub keeps only one pending job per group, so the sequencing via
`needs` also prevents a queued run from being replaced. The job receives only
`PRESTASHOP_READ_API_KEY` and `STANDARD_CUSTOMER_*`, calls pytest directly (no infrastructure
retry), runs the leak gate with `--forbid-generated-identifiers`, and uploads only
`raw-allure-results-order_confirmation` and `junit-metadata-order_confirmation` after the gate
passed (no HTML report, no failure artifacts, R-STATE-06). Its results are reported under the
`pre_submission` policy key: `publish-dashboard` merges both jobs into one `pre_submission`
record per run (`scripts/merge_dashboard_input.py` refuses to overwrite another job's file);
when the order job is skipped, the record contains the `critical` results only. On a pass the
job summary states that the order confirmation passed; on any other result it contains only the
run_id and *uncertain order state: an order may have been created; the project author verifies
manually* (R-STATE-05), never a URL, test name, or order reference.

**Manual verification after a non-pass.** The project author signs in to the training store
with the dedicated account, opens *Order history* and checks whether exactly one new order was
created by that run (compare with the orders before the run). The job is never retried. Dispatch
it again only after this verification and after the fix, and only while the approved product's
stock stays above `min_stock` in `data/products.json` (each confirmed order uses one item).

**Known deviations – job timeouts.** Section 4.7 sets no timeout for `quarantine` (15 min),
`diagnostic` (30 min), `publish-dashboard` (10 min) and `order_confirmation` (15 min); these
CI-only values live in `CI_ONLY_JOB_TIMEOUT_MINUTES` in `config/settings.py`. The 30-minute
`pre_submission` budget of 4.7 is the timeout of `pre_submission-critical`; `order_confirmation`
has its own 15 minutes.

Test jobs run pytest through `scripts/run_pytest_with_infra_retry.py` (one retry only for a
preflight-confirmed infrastructure failure, R-RETRY-02). Before any upload,
`scripts/check_run_outputs.py` scans results for secrets, personal data and forbidden files;
if it fails, nothing is uploaded. In `scheduled_registration`, `order_confirmation` and
`nightly-ui` it runs with `--forbid-generated-identifiers`, which also fails on any `ps-reg-` or
`ps-guest-` text and on order-confirmation URL fragments (`id_order=`,
`order-confirmation?`). `scripts/check_published_report.py` refuses the same values in every
file before publication.
Local use:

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

## Allure dashboard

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

**Dashboard content.** The start page lists one Allure report per suite (`nightly`, `pr_smoke`;
`scheduled_registration` and `pre_submission` appear after their first published run) and links
to `metrics.html` with *PR smoke feedback time* and *Test stability*. Every publication adds the
run to the suite history in `dashboard-history/<suite>/`, pruned to the retention in
`config/reporting_policy.py`, so the reports show trends, status changes and retries across runs.
Data arrives automatically – no manual upload – from `pr_smoke` runs (pull requests from
branches of this repository or a manual `workflow_dispatch` with `suite` = `pr_smoke`) and from
the scheduled runs (nightly at 01:00 UTC, registration on Mondays at 06:00 UTC).

**Who has access and why public publishing is acceptable.** The repository and its Pages site
are public, so anyone with the URL can read the dashboard; an unguessable URL is not access
control. This is acceptable because only sanitized aggregates are published (R-ART-09,
R-REP-02): test names, statuses, durations, retry counts, markers, the commit SHA and the CI
run link. No attachments, error messages, stack traces, request/response data, screenshots,
URLs with query strings, credentials or personal data are published. Failure details stay in
the restricted, short-lived workflow artifacts that only repository collaborators can download.
`check_published_report.py` fails the job (and nothing is pushed) on any CI secret value,
personal data pattern, generated identifier (`ps-reg-`, `ps-guest-`) or order-confirmation URL
fragment (`id_order=`, `order-confirmation?`) in any file, including vendor assets; on a
forbidden file; on an unexpected binary; or on an analytics snippet.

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

Parts of the strategy that are not implemented yet (R-EVID, R-REP-04/05, 6.5). They concern
reporting, notifications and evidence records, and helpers without a current use, not test
coverage, so the chapter 3 risk coverage table above is unaffected.

- **Registration failure notification (6.2):** the `scheduled_registration` policy key keeps
  its `on_failure` notification setting, but nothing sends it until the `notify` job exists;
  the test owner checks the weekly job summary. A manual re-run of the job reuses the run_id,
  so the email collides and the run fails visibly.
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
