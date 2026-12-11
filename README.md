# PrestaShop TESENA Test Automation

Automated UI tests (Playwright for Python) and read-only Webservice API tests for the
[PrestaShop TESENA](https://prestashop.tesena.com/) training store, with a GitHub Actions CI
pipeline and Allure reporting.

- [Test automation strategy](./docs/test-automation-strategy-prestashop.md) – the binding specification (architecture, rules, CI/CD, reporting)
- [Allure Dashboard](https://ankovacsova-coder.github.io/prestashop-test-automation/) – live results of the CI runs

Rules for contributors and AI agents are in [`AGENTS.md`](./AGENTS.md).

## Clone & Prerequisites

```bash
git clone https://github.com/ankovacsova-coder/prestashop-test-automation.git
cd prestashop-test-automation
```

Alternatively clone over SSH (first [add an SSH key to your GitHub account](https://docs.github.com/en/authentication/connecting-to-github-with-ssh)):

```bash
git clone git@github.com:ankovacsova-coder/prestashop-test-automation.git
```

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

> **Test account:** tests that require sign-in need your own test account. Register it on the
> training store and put its credentials into your local `.env`. For CI, add the same values
> to the GitHub Repository Secrets.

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
checks, nightly runs and dedicated jobs for registration and order confirmation. Sanitized
results are published to the
[Allure Dashboard](https://ankovacsova-coder.github.io/prestashop-test-automation/).
Details: chapters 5 and 6 of the [strategy](./docs/test-automation-strategy-prestashop.md).
