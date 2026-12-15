# PrestaShop TESENA Test Automation

Automated UI tests (Playwright for Python) and read-only Webservice API tests for the
[PrestaShop TESENA](https://prestashop.tesena.com/) training store, with a GitHub Actions CI
pipeline and Allure reporting.

- [Test automation strategy](./docs/test-automation-strategy-prestashop.md) – the binding specification (architecture, rules, CI/CD, reporting)
- [Allure Dashboard](https://ankovacsova-coder.github.io/prestashop-test-automation/) – live results of the CI runs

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

## Test Suites and Markers

All markers are registered in `pytest.ini` (`--strict-markers`). Every test has one area marker,
one priority marker and (except the registration and order-confirmation exceptions) one suite marker.

| Kind | Markers |
| --- | --- |
| Area | `catalog`, `cart`, `checkout`, `login`, `registration`, `account`, `order_confirmation`, `localization`, `api` |
| Priority | `p1` (critical), `p2` (high) |
| Suite | `smoke` (PR checks and nightly), `regression` (nightly), `quarantine` (visible separate job, blocks nothing) |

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

- **Where:** the [Allure Dashboard](https://ankovacsova-coder.github.io/prestashop-test-automation/),
  served by GitHub Pages from the `gh-pages` branch.
- **Data source:** raw Allure results of the CI jobs. The `publish-dashboard` job sanitizes them
  with a fail-closed allowlist (`scripts/sanitize_allure_results.py`), merges them per suite and
  keeps the history. `scripts/check_published_report.py` scans the output before publishing and
  fails the job on any finding.
- **Access:** publicly readable by anyone. Only the repository owner can publish to it
  (pushing and GitHub settings are done exclusively by the owner).
- **Why public is acceptable:** the target is a shared training store, not a production system,
  and the repository is public by agreement with the instructor (GitHub Pages on a free account
  requires it). The dashboard shows only allowlisted, non-personal data: test names, status,
  duration, suite, risk area and run links.
- **Never published:** traces, screenshots, videos, credentials, API keys, personal data, raw
  results or CI artifacts. Trace upload is not used while the repository is public.
