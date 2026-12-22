# PrestaShop TESENA Test Automation

Automated UI tests (Playwright for Python) and read-only Webservice API tests for the
[PrestaShop TESENA](https://prestashop.tesena.com/) training store, with a GitHub Actions CI
pipeline and Allure reporting.

- [Test automation strategy](./docs/test-automation-strategy-prestashop.md) – the binding specification (architecture, rules, CI/CD, reporting)
- [Allure Dashboard](https://ankovacsova-coder.github.io/prestashop-test-automation/) – live results of the CI runs per suite
- [Metrics](https://ankovacsova-coder.github.io/prestashop-test-automation/metrics.html) – PR smoke feedback time, test stability, triage and maintenance metrics

Rules for contributors and AI agents are in [`AGENTS.md`](./AGENTS.md).

## Prerequisites

- **Python 3.14** (`>=3.14,<3.15`) – the only supported version.
- **Node.js** (version in `.nvmrc`) – only for the local Allure dashboard preview; running tests does not need it.

## Install

The project uses `pyproject.toml` instead of `requirements.txt`.

```powershell
py -3.14 -m venv .venv                  # Linux/macOS: python3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1            # Linux/macOS: source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m playwright install chromium   # Linux: python -m playwright install --with-deps chromium
```

## Configure (`.env`)

Copy `.env.example` to `.env` and fill in the values. `.env` is never committed.

| Variable | Needed by |
| --- | --- |
| `TEST_ENV` | All UI/API tests; the only allowed value is `training` |
| `PRESTASHOP_READ_API_KEY` | API tests and API-based fixtures |
| `STANDARD_CUSTOMER_EMAIL`, `STANDARD_CUSTOMER_PASSWORD` | Tests that sign in |

> **API key:** the read-only API key (`PRESTASHOP_READ_API_KEY`) is available from the course
> instructor. Never commit it or share it publicly. For CI, add the same values
> to the GitHub Repository Secrets.

> **Test account:** tests that require sign-in need your own test account. Register it on the
> training store and put its credentials into your local `.env`. For CI, add the same values
> to the GitHub Repository Secrets. Do not share the account with anyone running tests at the
> same time (R-PAR-03).
>
> The order-confirmation test additionally needs the account to have exactly one saved
> **Czech** address, used for both delivery and invoice. Create it once manually in the store
> (*Your account → Addresses*); tests never create or edit addresses. Without it, only that test
> fails with a "manual prerequisite" message. It runs only in its dedicated CI job, so local
> runs are not affected.

Unit tests and `pytest --collect-only` do not need any `.env`.

## How to Run Tests

Static checks and unit tests (no `.env`):

```powershell
ruff check .
ruff format --check .
mypy
pytest tests/unit
```

Read-only API tests:

```powershell
pytest tests/api -n auto --maxprocesses 4
```

UI smoke tests:

```powershell
pytest -m smoke tests/ui
```

UI regression tests. The store is shared and often slow from a local machine, so raise the
timeout on the command line only (never in `pytest.ini`):

```powershell
pytest -m "regression and not smoke" tests/ui --timeout=900
```

Registration and order-confirmation tests never run locally; they are deselected outside their CI jobs.

Every pytest run writes `allure-results/`, and the session end scans that folder for secrets.
Delete the folder from time to time; with tens of thousands of old files the run seems to hang
after the last test.

## Test Suites and Markers

All markers are registered in `pytest.ini` (`--strict-markers`). Every UI and API test has one
area marker, one priority marker and (except the registration and order-confirmation exceptions)
one suite marker; a quarantined test additionally has `quarantine`. Unit tests (`tests/unit`)
carry no markers. Details: section 4.4 of the strategy.

| Kind | Markers |
| --- | --- |
| Area | `catalog`, `cart`, `checkout`, `login`, `registration`, `account`, `order_confirmation`, `localization`, `api` |
| Priority | `p1` (critical), `p2` (high) |
| Suite | `smoke` (PR checks and nightly), `regression` (nightly) |
| Additional | `quarantine` (R-RETRY-05: separate visible job, blocks nothing) |

| CI suite | Trigger | Selection |
| --- | --- | --- |
| `pr_smoke` | every pull request, manual | `smoke and not quarantine` |
| `nightly` | daily 01:00 UTC | `(smoke or regression) and not quarantine` |
| `quarantine` | nightly, separate job | `quarantine` |
| `scheduled_registration` | weekly cron removed after submission (R-STATE-02) | `registration` |
| `pre_submission` | manual | `p1` tests; the order-confirmation test only with `confirm_order=true` |
| `diagnostic` | manual | marker expression from the input, never registration or order confirmation |

`pre_submission` supports the submission decision, which is a manual checklist of the author
(strategy 6.5): critical results are checked directly in the CI run, the dashboard is only a
supplement. An order confirmation that did not run is "not verified", never "passed".

## Project Structure

| Directory | Content |
| --- | --- |
| `tests/` | `ui`, `api` and `unit` tests with business assertions and markers |
| `pages/` | Page objects: locators and actions only |
| `flows/` | Repeated multi-page journeys (checkout up to order review) |
| `fixtures/` | pytest fixtures (browser context, cart, customers, artifacts) |
| `clients/` | `PrestaShopWebserviceClient`, the only layer talking to `/api/` |
| `config/` | Environments, settings and the reporting policy |

Other directories (`data/`, `factories/`, `scripts/`, `support/`) are described in section 4.1 of the strategy.

## CI & Allure Dashboard

Tests run automatically on GitHub Actions (`.github/workflows/tests.yml`): pull-request smoke
checks, nightly runs and dedicated jobs for registration and order confirmation.
Details: chapters 5 and 6 of the [strategy](./docs/test-automation-strategy-prestashop.md).

### Dashboard

- **Where:** the [Allure Dashboard](https://ankovacsova-coder.github.io/prestashop-test-automation/)
  (one Allure report with run history per suite) and the
  [metrics page](https://ankovacsova-coder.github.io/prestashop-test-automation/metrics.html),
  served by GitHub Pages from the `gh-pages` branch.
- **Metrics shown (strategy 6.3):** PR smoke feedback time (last, median, max, trend), test
  stability per test (statuses, retries, status changes), confirmed false-failure rate, failures
  attributed to the application, time to first triage, overdue untriaged failures and monthly
  maintenance cost. A metric without usable data shows "insufficient data", never 0.
- **Data source and flow:**
  1. Test jobs upload raw Allure results as CI artifacts.
  2. The `publish-dashboard` job (after PR, nightly and non-diagnostic manual runs)
     sanitizes them with a fail-closed allowlist (`scripts/sanitize_allure_results.py`), restores
     the history from `gh-pages`, runs `allure generate` per suite and prunes old history.
  3. It reads triage decisions from `triage-records.jsonl` on the `evidence` branch (written by
     the `record-triage` workflow, see [Triage](#triage-of-a-ci-failure)) and builds
     `metrics.html` with `scripts/build_dashboard_metrics.py`.
  4. `scripts/check_published_report.py` scans the output and fails the job on any finding;
     only then is `gh-pages` pushed. Nothing is uploaded manually.
- **Pages deployment (observed, not guaranteed):** the workflow has no separate deploy step;
  GitHub Pages serves the pushed `gh-pages` branch. After the first publication the dashboard
  went live. After a change to publication, check that the "Generated" time on the public
  `metrics.html` matches the latest `publish-dashboard` run.
- **Access:** publicly readable by anyone. Only CI writes to `gh-pages` and `evidence`
  (`GITHUB_TOKEN`); repository settings are changed only by the owner.
- **Why public is acceptable:** the target is a shared training store, not a production system,
  and the repository is public by agreement with the instructor (GitHub Pages on a free account
  requires it). The dashboard shows only allowlisted, non-personal data: test names, status,
  duration, suite, risk area and run links. The `evidence` branch is public too and holds only
  the allowlisted triage fields (R-EVID-03), no free text; the metrics page shows aggregates only.
- **Never published:** traces, screenshots, videos, credentials, API keys, personal data, raw
  results or CI artifacts. Trace upload is not used while the repository is public.

### Local preview

Needs Node.js (`.nvmrc`). Run any tests first; then:

```powershell
python -m scripts.sanitize_allure_results --input allure-results   # writes allure-dashboard-results/
npm ci
npx allure generate allure-dashboard-results                       # writes allure-report/reports/local/
npx allure open allure-report/reports/local
```

All three folders are git-ignored.

## Triage of a CI failure

Every failed test in `pr_smoke`, `nightly`, `quarantine`, `pre_submission` or
`scheduled_registration` gets a first decision by 23:59:59 Europe/Prague on the next working day
after the run (R-EVID-01). Decisions are recorded only through the **record-triage** workflow:

1. In the failed `tests` run, note the run ID (number in the URL) and the attempt.
2. Run **record-triage** with `mode = list` and that `run_id` / `run_attempt`. The job summary
   lists the failed tests per job as JUnit `classname::name`.
3. Decide the cause (`category`), `flaky_state` and `false_signal` (the local
   [`ci-triage`](./.github/agents/ci-triage.agent.md) agent may propose a decision; you decide).
   If the cause is still unclear, record nothing yet: the failure stays `awaiting_analysis`.
4. Run **record-triage** with `mode = record`: the same `run_id` and `run_attempt`, the `job`,
   the `junit_id` copied from step 2, the decision fields and `decided_at` (UTC time of the
   decision, optional). `backfill = true` only for an older failure whose identity you take from
   the job log.
5. The next publication (PR, nightly, or a manual non-diagnostic run) reads the record and
   updates `metrics.html`: "Triage evidence: loaded (N records ...)".
