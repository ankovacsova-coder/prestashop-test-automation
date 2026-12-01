# PrestaShop TESENA test automation

UI (Playwright for Python) and read-only Webservice API tests for the
[PrestaShop TESENA](https://prestashop.tesena.com/) training store.
The binding specification is [`docs/test-automation-strategy-prestashop.md`](docs/test-automation-strategy-prestashop.md);
rules for contributors and AI agents are in [`AGENTS.md`](AGENTS.md).

> Status: stage 2 – read-only Webservice client and API tests. UI tests, CI workflows,
> and the Allure dashboard are not implemented yet.

## Prerequisites

- Python 3.14 (pinned by `requires-python` in `pyproject.toml`).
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
```

Regular UI suites (serial) cover the guest checkout up to order review, localisation and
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
