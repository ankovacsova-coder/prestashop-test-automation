# Test Automation Strategy: PrestaShop TESENA

**Version:** 3.1  
**Date:** 2026-12-17  
**Application under test:** [PrestaShop TESENA](https://prestashop.tesena.com/)  
**Purpose:** Test automation strategy for a training e-commerce instance: risks, priorities, framework, CI/CD, and reporting. It is also the binding brief for the test repository.

## How to read this document

Chapters 1–3 answer why, what, at which level, and how often to automate. Chapters 4–6 describe the framework, CI/CD, and reporting. Exploration findings are in [Appendix A](#appendix-a-current-application-state-and-open-findings).

| Role | Where to look |
| --- | --- |
| E-shop Product Owner (the instructor during the course) | Context, chapter 3, 6.5 |
| Project author | Chapters 2, 3, 6.3, 6.5 |
| Test owner | 5.1, 5.4, 6.2, 6.3 |
| PR author and reviewer | 4.4, 4.5, 5.6, R-EVID |
| E-shop development team | 5.3 |
| AI agent building the repository | Chapters 4–6, the rule index, `AGENTS.md` |

### Binding rule index

Every binding rule is stated in exactly one place and has an ID. Other chapters only reference it; in case of conflict, the home section prevails. `AGENTS.md`, code comments, and code review use the same IDs.

| ID | Topic | Home section |
| --- | --- | --- |
| R-API | Read-only Webservice API and API key | [4.2](#42-concrete-framework-elements) |
| R-PRE | Prerequisites for adding a scenario to a suite | [4.3](#43-data-configuration-and-credentials) |
| R-STATE | Controlled state-changing exceptions: registration and order confirmation | [5.1](#51-test-suites-and-failure-decisions) |
| R-RETRY | Retry and flaky tests | [5.4](#54-flaky-test-rule) |
| R-PAR | Test isolation, parallel execution, and time limits | [5.5](#55-performance-isolation-and-parallelism) |
| R-REP | Reporting policy, notifications, and dashboard publication | [6.1](#61-tools-data-source-and-implementation-rules) |
| R-EVID | Triage and maintenance evidence for metrics | [6.3](#63-metrics-and-allure-dashboard) |
| R-ART | Artifacts, sensitive data, and access | [6.4](#64-sensitive-data-access-and-retention) |

## Strategy context and scope

The application is a shared PrestaShop 8 training instance, not a production store. In scope are safely automatable customer features: catalogue and search, product details and variants, cart, prices and discounts, language and currency, checkout through order review, and one controlled order-completion journey with the project's dedicated account (R-STATE). Performance, load, security, accessibility, and mobile testing are out of scope.

Available: an independent test repository (Python, pytest, Playwright for Python), the store URL, PrestaShop Webservice documentation, and a read-only API key. Not available: application source code, its repository and CI/CD, a dedicated environment, and business rules for prices, taxes, payments, and shipping; expected values therefore come from a recorded baseline (R-PRE-03). The instructor confirmed that the store will not be changed or reset during the course; users and orders remain. The repository is public on a free GitHub account (4.7, R-ART-09).

```mermaid
flowchart LR
    U[Customer] --> C[Catalogue / Search]
    C --> D[Product details]
    D --> K[Cart]
    K --> O[Order]
    L[Language and currency] -. affects .-> C
    L -. affects .-> D
    L -. affects .-> K

    subgraph Automation
      API[Read-only API tests]
      UI[Small UI smoke suite]
      R[Nightly regression suite]
    end

    API --> R
    UI --> R
```

## 1. Information sources

| Source | Status | Use |
| --- | --- | --- |
| Public application | Available | Explore flows, labels, and stable selector candidates. |
| Manual exploration notes and screenshots | Available | Appendix A, risk analysis, representative scenarios. |
| User stories, acceptance criteria, business rules | Missing | Tests cover observable behaviour against a recorded baseline (R-PRE-03). |
| Source code, application repository, change history | Unavailable | No unit, integration, or application CI; only the independent test repository. |
| PrestaShop 8 Webservice documentation and read-only key | Available, verified | Primary reference for `/api/`; usage under R-API. |
| Manual test cases, defect history, analytics, support data | Missing | Replaced by explicit assumptions in chapter 3. |
| Test environment, accounts, data rules | Partially available | Shared instance without reset; dedicated account exists; registration is a controlled exception (R-STATE); approved products under R-PRE. |
| Payment, delivery, and email dependencies | Missing | No sandbox; only offline payment methods are used. |
| Logs and HAR | Partially available | Browser DevTools/HAR for exploration; no server logs. |

Open items: data management beyond read-only (creating products, stock, accounts, cleanup) needs a separately approved mechanism (R-API); a channel for announcing instance changes and the possibility of `data-testid` selectors are unknown, so the most stable existing attributes are used (4.4). The checkout baseline for the chapter 3 combinations was recorded on 27 Nov 2026 (Appendix A).

## 2. Five Test Automation Architect decisions

### 2.1 Why automate?

To answer quickly and repeatedly: **does the safely verifiable part of the purchase journey still work?** — finding a product, understanding its price, adding the correct variant to the cart, and reaching order review. Automation also reduces repetitive checks across languages and currencies and provides evidence for test-code merge and submission decisions. The value is not the number of scripts.

### 2.2 What should and should not be automated?

Automate stable, frequent, business-critical flows: product discovery, variants, cart, price and currency, guest address, and payment availability through order review. Use the read-only API for fast checks of catalogue data; this is not exhaustive combination coverage.

Do not automate initially: subjective visual quality and UX; one-off marketing content; every filter/size/colour combination through UI (use API where possible); real card charging, email, or other uncontrolled external services; broad account features (order history, credit slips, wishlists, GDPR data, notifications). Registration and order confirmation are non-blocking controlled exceptions (R-STATE); a missing prerequisite fails clearly as a data or environment issue (R-PRE-02).

### 2.3 At which test level?

| Level | Role |
| --- | --- |
| Unit | Only for helper scripts of the test repository; the application source is unavailable. |
| API | Preferred for reading products, variants, stock, categories, currencies, and other exposed resources (R-API). Cannot create or clean data or verify cart-calculation rules. |
| UI end-to-end | A few flows proving the real customer interface: search, variant, cart, and order review for a guest or the dedicated user. |
| Manual / exploratory | New or unclear behaviour, visual and translation quality, usability, external integrations. |

UI remains the source of truth for customer journeys and presentation; recurring data combinations move to API where they can be verified without writes.

### 2.4 How often should tests run?

PR smoke and fast API tests on every test-repository PR (target within 10 minutes); nightly regression and the quarantine suite at 01:00 UTC; a manual pre-submission check; and an on-demand diagnostic suite. The weekly registration schedule was removed after submission (R-STATE-02). Contents, triggers, blocking, and owners are defined in [5.1](#51-test-suites-and-failure-decisions). Suites do not derive from store deployments, which are unknown. "Rerun until green" is prohibited (R-RETRY).

### 2.5 How will we know automation works?

By value to the team, not test count. The metrics are PR feedback time, confirmed false-failure rate, failures attributed to the application, time to first triage, overdue untriaged failures, and maintenance cost. Their definitions, sources, targets, and actions are in [6.3](#63-metrics-and-allure-dashboard); targets are revised once real pipeline data exist. A test is added only when it covers a clear risk and its value exceeds its maintenance cost.

## 3. Key areas selected for automation

| Risk area | Representative scenario | Priority | Prerequisites and limits | Level and frequency |
| --- | --- | --- | --- | --- |
| Purchase flow and cart | A customer adds an available variant to the cart; the cart shows the correct product, quantity, and price. | 1 – critical | Stable product, available variant, isolated cart, baseline price (R-PRE). | UI happy path and API prerequisite check on every PR. |
| Price, discount, language, and currency | Switching CZK/EUR/USD shows the correct symbol and amounts on detail, cart, and checkout; EN and CS show the corresponding text. | 1 – critical | Prices and discounts from the baseline (R-PRE-03). Representative `/en/`+CZK, `/cs/`+EUR, `/cs/`+USD with a Czech address. API verifies currencies and active state only (R-API-05). | API on every PR; UI nightly and before submission. |
| Checkout, payment, consents | An English guest switches currency, enters a Czech address, and reaches order review with an offline payment and mandatory consents; the dedicated user confirms one order. | 1 – critical | No dynamic shipping or variant-group IDs; pairwise, not Cartesian, coverage. Order confirmation only under R-STATE-03. | Order review nightly; confirmation only in `pre_submission`. |
| Catalogue, search, images | Searching "Hummingbird" finds the product; product images load on card and detail. | 2 – high | Known products; not part of the blocking smoke suite. No API resource for images assumed. | API on every PR; UI nightly. |
| Registration, sign-in, address validation | Registration with a valid `MM/DD/YYYY` birth date; dedicated-user sign-in; guest address errors for country/state/postcode and missing consents. | 2 – high | Registration only under R-STATE-02; no order confirmation. | Registration weekly; sign-in and validation nightly; API reference data on every PR. |

Implementation order is in 4.6.

## 4. Basic test automation framework structure

The framework separates business intent from technical detail: a test states the risk and the assertion, a page object knows how to interact with a page, a fixture prepares the initial state and cleans only state with a confirmed safe process, and configuration selects the environment. The API key is read-only, so the API verifies data but never creates, changes, or cleans it; a factory generates only local input data.

### 4.1 Project structure and responsibilities

Folders are introduced only when they have a concrete first use (4.6). Python runs tests and scripts (`requires-python` in `pyproject.toml`); Node.js (version in `.nvmrc`) is used only to generate the Allure dashboard (6.1).

| Part | Responsibility |
| --- | --- |
| `tests/ui`, `tests/api` | Customer scenarios and read-only API checks with business assertions and markers (4.4). |
| `tests/unit` | Unit tests of helper scripts, data schemas, and workflow structure. |
| `pages`, `pages/components` | Locators and actions on one page or component; no scenario, test data, or assertions (4.4). |
| `flows` | Multi-page sequences, introduced on the second real use. |
| `fixtures`, `conftest.py` | Isolated browser context, guest inputs, cart, locale; enforcement of R-STATE and R-ART (4.2). |
| `clients` | `prestashop_webservice_client.py`, the only `/api/` layer (R-API). |
| `data`, `data/schemas` | Versioned baseline and reference data with JSON Schemas (4.2, R-PRE); `maintenance-records.jsonl` (R-EVID-02). No secrets or personal data. |
| `factories` | Non-conflicting local inputs such as a guest address. |
| `config` | `environments.py`, `settings.py`, `reporting_policy.py` (4.3, R-REP-01). |
| `scripts` | Sanitization, published-output checks, policy export, metrics, evidence recording, infrastructure retry (5.4, 6.1, 6.3). |
| `support` | Technical utilities without page knowledge (IDs, run metadata, money, triage and maintenance validation). |
| `i18n` | Expected critical text for localisation tests only. |
| `.github/workflows/tests.yml` | All test suites, aggregation, `publish-dashboard` (5.1, 6.1). |
| `.github/actions/prepare-test-job`, `.github/actions/finish-test-job` | Composite actions shared by all test jobs: Python and browser setup; job summary and policy-gated uploads. A change to these steps is made in one place. |
| `.github/workflows/record-triage.yml`, `.github/pull_request_template.md` | Triage form and maintenance checkpoint (R-EVID). |
| `.github/skills/add-test`, `.github/agents/ci-triage.agent.md` | AI skill for adding a test under these rules; read-only agent that proposes a first triage decision (R-EVID-01). |
| `allurerc.mjs`, `package.json`, `package-lock.json`, `.nvmrc` | Allure Report 3 configuration and pinned versions (6.1). |
| `.gitignore` | Entries from R-ART-07 and `node_modules/`. |
| `README.md`, `AGENTS.md` | Prerequisites, how to run tests and the dashboard, links; agent rules referencing the rule IDs. |

### 4.2 Concrete framework elements

**Page objects and flows.** `HomePage`, `SearchResultsPage` (with `ProductCard`), `ProductDetailPage`, `CartPage` (with `CartItem`), `CheckoutPage`, `LoginPage`, and `RegistrationPage`. `CheckoutFlow.prepare_order(customer, checkout_scenario)` performs the journey from a prepared cart to order review; it neither judges the result nor confirms an order (only an R-STATE-03 test may). Cart assertions stay in the test; a shared `CartFlow` assertion appears only on its second real use and is still called from the test body.

**API client.** `PrestaShopWebserviceClient` takes `api_url` and the key from configuration and provides `get_api_root()`, `get_resource_schema(resource)`, and `list_resources(resource, filters, display, limit)`. It returns parsed responses without assertions. Confirmed GET resources are in Appendix A.

**R-API rules: read-only Webservice API and key**

- **R-API-01:** `PrestaShopWebserviceClient` is the only layer that communicates with `/api/`. It provides GET methods only; POST, PUT, PATCH, or DELETE fails locally before a request is sent.
- **R-API-02:** The key is passed only in the `Authorization` header (Basic Auth, empty password), never in a URL, source code, method parameter, log, or report.
- **R-API-03:** A test uses only resources exposed for the key by the root `/api/` response, never resources assumed from general documentation.
- **R-API-04:** `customers`, addresses, and orders are not read without an explicit test purpose and approval. Queries never use unrestricted `display=full` and limit responses with `display`, `filter`, and `limit`.
- **R-API-05:** The API never creates, changes, or cleans up store state. The API `price` is not compared with a UI price because it excludes tax and context rules; UI prices are verified against the baseline (R-PRE-03).

**Fixtures**

| Fixture | Purpose |
| --- | --- |
| `locale` | Clean browser context with explicit `/en/` or `/cs/` (R-PAR-01). |
| `product_in_stock` | Verifies the approved product and variant through `products`, `combinations`, and `stock_availables` (`id_product`, `id_product_attribute`, `quantity`, `depends_on_stock`, `out_of_stock`); for a product with combinations, the combination row, otherwise the `id_product_attribute = 0` row. Failure is a labelled data failure (R-PRE-02). |
| `clean_cart` | Isolated or emptied cart before the test; only safe cart cleanup after it. |
| `guest_checkout` | Guest address and cart through order review; no account or order. |
| `logged_in_customer` | Signs in the dedicated account from secrets through the UI inside the sensitive browser context; no `storage_state` is created or reused (R-ART-07). Empties the server-side cart before and after (R-PAR-03). |
| `registration_enabled`, `order_confirmation_enabled` | Stop the test unless the R-STATE-02/03/04 conditions hold before the form is submitted. For order confirmation, the single-marker condition applies to that separate pytest run. |
| `sensitive_artifacts_disabled`, `non_sensitive_failure_artifacts` | Browser context without recording, or with recording for permitted markers, created before navigation (R-ART-01, R-ART-03). |

**Test data.** `products.json` holds approved products: ID, navigation-only URL slug (never an oracle), combination or `0`, baseline price per currency including any discount, and `min_stock`; the API-name language is explicit. `checkout-scenarios.json` holds a small risk-based matrix of country, currency, customer type, and the baseline of offered shipping and payment methods. `locale-expectations.json` and `i18n/` hold critical text and currency formats for localisation tests only. `catalog.json` holds reference-data expectations for API tests. Discount codes are not used (no UI field confirmed). Every data file has a JSON Schema validated by `tests/unit/test_data_schemas.py`.

### 4.3 Data, configuration, and credentials

Data in `data/` is small, versioned JSON; a change of price, variant, or stock is a reviewed dataset change. A UI test creates only temporary state (browser context, cart); persistent side effects are limited to those listed in R-STATE-01 and the R-STATE exceptions.

#### R-PRE rules: execution prerequisites

- **R-PRE-01:** The table below is the single authoritative source of prerequisite status. A scenario joins an automated suite only after its prerequisites are recorded in a dataset or operating documentation, and a blocking suite only after they are confirmed.
- **R-PRE-02:** A missing prerequisite is not a reason to bypass the application or add a fragile test. An existing test fails clearly as a data or environment issue.
- **R-PRE-03 – test oracle:** Business rules for tax, exchange rates, rounding, discounts, shipping, and payment are unavailable. Expected values are a recorded baseline: values observed in the UI when the dataset was approved (price per currency, discounted price, shipping and payment methods per checkout scenario) stored in `products.json` and `checkout-scenarios.json`. Tests also verify rule-independent consistency: line total = unit price × quantity, cart total = sum of lines (plus shipping in checkout), and the symbol and format of the selected currency. A deviation is triaged (R-RETRY-04); a confirmed intended change updates the baseline in a reviewed PR.

| Area | Status |
| --- | --- |
| Smoke-test product | **Approved 27 Nov 2026:** sweater (product 2, combination 9 = size S, discounted). **Approved 30 Nov 2026 for the API dataset:** mug (product 6, no combination). Before every run: active, visible, verifiable through the API, stock ≥ `min_stock` (planned R-STATE-03 orders plus a margin; initially 10). The framed poster (product 4) is only a candidate. |
| Read-only API | **Confirmed:** HTTPS, GET-only key, catalogue, stock, and reference resources (R-API). |
| Price and product discount | **Decided:** baseline in CZK, EUR, and USD under R-PRE-03; owned by the project author. |
| Customer | **Created 27 Nov 2026:** dedicated account with one Czech address; credentials only in secrets. Registration uses `example.com` (RFC 2606, mail never delivered); the store registers without email confirmation, so a lost password means a new account and a secret update. |
| Checkout | **Recorded 27 Nov 2026** for CZ (EN+CZK guest and registered, CS+EUR, CS+USD), US, FR, and UK (Appendix A); only a Czech address offers a payment method. New combinations need a recorded baseline first. Order confirmation only under R-STATE-03. |
| Environment | **Confirmed:** shared instance with `/en/` and `/cs/`. Responsible person and outage channel are not known. |

#### Configuration and secrets

`config/environments.py` holds the single `training` environment (`base_url`, `api_url`); `TEST_ENV` accepts only `training`. `config/settings.py` holds timeouts, the registration domain and prefix (R-STATE-02), and lazy checks of required variables. `config/reporting_policy.py` is the single source of reporting rules (R-REP-01). `pytest.ini` holds markers and the global switch-off of recording artifacts (R-ART-01). The framework uses synchronous Playwright and pytest, no `asyncio`.

Versioned: environment name, URLs, timeouts, markers, product identifiers, baseline values, and variable names. Only in local `.env` and CI secrets: the read-only API key, dedicated-account credentials, and optional webhook URLs. `.env.example` lists names only (`TEST_ENV`, `STANDARD_CUSTOMER_EMAIL`, `STANDARD_CUSTOMER_PASSWORD`, `PRESTASHOP_READ_API_KEY`). A missing variable stops the run with an error naming it; the check is lazy (`TEST_ENV` on first use of the `settings` fixture, each secret on first use of the fixture that needs it), so unit tests and `pytest --collect-only` need no variables and each CI job receives only the secrets its suite needs.

### 4.4 Basic team rules

| Area | Code-reviewable rule |
| --- | --- |
| Naming | `test_<area>.py`, `<area>_page.py`, `<name>_component.py`, `<name>_flow.py`. Test functions are `test_<behaviour>`, for example `test_guest_customer_can_review_checkout_with_bank_transfer`. |
| Markers | Every UI and API test has one area marker (`catalog`, `cart`, `checkout`, `login`, `registration`, `account`, `order_confirmation`, `localization`, `api`) and one priority marker (`p1` critical, `p2` high, as in chapter 3). Outside the R-STATE exceptions, also one suite marker, `smoke` or `regression`; a quarantined test additionally has `quarantine` (R-RETRY-05). All markers are registered in `pytest.ini` with `--strict-markers`, which rejects unknown markers but does not enforce their presence; presence is checked in review against this checklist. Repository unit tests (`tests/unit`) carry no markers. Suites select tests only through the table below. Manual test-case IDs (`[TC-1245]`) are added only if a test-management tool exists. |
| Selectors | Prefer `data-testid` or another agreed stable attribute; until then, the most stable available attributes verified on both `/en/` and `/cs/`. No long CSS paths, `nth-child`, position-dependent XPath, or localised text in functional tests. |
| Repeated flows | A flow or shared assertion is added only on its second real use. |
| Page objects | Locators, actions, and synchronisation with real page state only; no `expect`, test data, fixed waits, or multi-page scenarios. |
| API client, flaky tests, sensitive data | Follow R-API, R-RETRY, and R-ART. Assess every new value for secrecy before adding it. |
| Ownership | Every test has an owner; reports show who analyses a failure and by when (R-EVID-01). |
| Parametrized IDs | Parametrized UI/API tests use safe `ids=` aliases; the collection hook stops the run when an ID may contain sensitive values (R-ART-06). |

| Suite (policy key) | pytest selection |
| --- | --- |
| `pr_smoke` | `-m "smoke and not quarantine"` |
| `nightly` | `-m "(smoke or regression) and not quarantine"` |
| `quarantine` | `-m quarantine` |
| `diagnostic` | Marker expression from the run input, always combined with `and not registration and not order_confirmation` |
| `scheduled_registration` | `-m registration` |
| `pre_submission` | Job `critical`: `-m "p1 and not quarantine and not registration and not order_confirmation"`; job `order_confirmation`: `-m order_confirmation` (6.5) |

### 4.5 Test-design rules

These rules are binding for AI agents as well and serve as a review checklist (see also `.github/skills/add-test`).

1. **One test verifies one named behaviour and expected result.** The exception is a labelled non-blocking end-to-end checkout journey (prepared cart to order review) in `nightly` and `pre_submission`, never in `pr_smoke`.
2. **Arrange–Act–Assert.** Fixtures or factories prepare, page objects or flows act, and business assertions are visible in the test. Page objects expose `Locator` objects for verified values and may wait for page load, but never decide correctness.
3. **Assertions verify business meaning, not only existence.** A cart test checks product, variant, quantity, line price, and total. An API test checks success, schema, and a concrete value of an approved resource, never a whole body or unstable values (generated IDs, timestamps, unguaranteed ordering).
4. **Every test is repeatable in isolation;** parallel execution follows R-PAR.
5. **API verifies data and prerequisites, UI verifies customer behaviour** (R-API-03, R-API-05). Database state and administration are not asserted.
6. **Functional and localisation checks do not mix.** Functional tests start with an explicit localised URL and stable selectors; localisation tests compare only predefined critical text.
7. **A test must not hide failure:** no unjustified `skip`, empty or broad `except`, conditional assertion, or ignored action failure. In review, break one expected value and verify that the test fails.

### 4.6 Initial framework increments by priority

| Order | Increment | Covered risk |
| --- | --- | --- |
| 1 | Webservice client and `test_webservice_access.py` | API availability, read-only permissions, actual resources (R-API). |
| 2 | `test_products_api.py`, `test_catalog_api.py`, API data fixture | Product, multilingual name, variant, stock, and reference data without state changes. |
| 3 | Home, search, detail, and cart pages; `product_in_stock`; `test_cart.py` | English smoke: find product → detail → variant → cart → verify product, quantity, price. |
| 4 | `CheckoutPage`, `guest_checkout`, `CheckoutFlow`, checkout scenario | English guest → currency switch → Czech address → offline payment → consents → order review. `test_order_confirmation.py` only after the R-STATE-03/04 safeguards. |
| 5 | `locale`, `i18n/`, `test_localization_currency.py`, search and image scenario | Czech/English locale and currency display; image display. |
| 6 | Negative checkout scenarios | Consents and country/state/postcode dependencies without account or order. |
| 7 | Registration and login pages, `customer_factory.py`, `test_registration.py`, `registration_enabled`, separate CI job | Registration, sign-in, birth date, consents under R-STATE-02. |

**MVP:** increments 1–4 with test-code checks, `pr_smoke`, `nightly`, and `publish-dashboard`. Until an increment exists, its chapter 3 risk is reported as not covered by automation.

### 4.7 Technical baseline and Definition of Done

| Area | Decision |
| --- | --- |
| Browser and viewport | Chromium in all suites; Firefox and WebKit only in the diagnostic suite. Desktop 1280×720; no mobile. |
| Runtime and dependencies | Python 3.14 locally and in CI (`requires-python = ">=3.14"`, read by `actions/setup-python`). Runtime: `pytest`, `pytest-playwright`, `pytest-xdist` (API only), `pytest-timeout`, `pytest-html`, `allure-pytest`, `httpx`, `jsonschema`, `python-dotenv` (real environment variables take precedence; CI has no `.env`). Development: `ruff`, `mypy`, `pip-audit`. All declared in `pyproject.toml`; no `requirements.txt`. |
| Timeouts | `expect` 10 s, navigation 30 s, single test 120 s. Jobs: test-code checks 10 min, `pr_smoke` 15 min, `nightly` 45 min, `pre_submission` 30 min, `scheduled_registration` 15 min. |
| Repository and GitHub plan | Public repository on a free account by agreement with the instructor; logs, summaries, and artifacts are public (R-ART-09). Scheduled workflows are disabled after 60 days without repository activity. |
| Branch protection | Ruleset on `main`: changes only through a PR, required checks `test-code-checks` and `pr_smoke`, no force push, 0 required approvals (single author, self-review against 4.4 and 4.5). Enabled by the repository owner after `nightly` passes 5 consecutive runs. Until the ruleset is enabled, GitHub enforces nothing: "blocks a test-code merge" in 5.1 is then the author's manual decision not to merge a PR with a red check. |
| Forks | No secrets for fork PRs, so `pr_smoke` runs only for branches of this repository. `pull_request_target` is never used. |
| Workflow permissions | Default `contents: read`. Only `publish-dashboard` and the `record` job of `record-triage` have `contents: write`; `publish-dashboard` uses `concurrency: gh-pages`. Composite actions receive no secrets and pass inputs to shell only through `env`. |
| Load on the shared instance | At most 4 parallel API requests; UI serial by default (R-PAR-02); no load tests. |
| Definition of Done | Passes the 4.4 and 4.5 checklists; fails when an expected value is deliberately broken; passes 5 consecutive nightly runs before joining a blocking suite; README updated if the way of running changes. |

## 5. CI/CD strategy for automated tests

Only the independent test repository is available, so the strategy cannot require application status checks, merge blocking in the application, or deployment gates. The pipeline validates test-code changes and regularly or manually checks the public training store. The store is shared: automation never deliberately changes products, prices, or stock, and creates persistent state only as allowed by R-STATE.

### 5.1 Test suites and failure decisions

| Suite | Contents | Trigger | Blocking | Result owner |
| --- | --- | --- | --- | --- |
| Test-code checks | Formatting, linting, type checks, dependency audit, `pytest --collect-only`, unit tests. No URL or credentials. | Every PR and merge to `main`. | **Blocks a test-code merge** (enforced by GitHub only once the 4.7 ruleset is enabled; until then a manual decision). | PR author. |
| `pr_smoke` | UI and `/api/` availability, permitted resource schemas, approved product/variant/stock, search → detail → cart. | Every PR and manual run. | **Blocks a test-code merge** (as test-code checks, 4.7), never the store. | PR author. |
| `nightly` | Risk-based coverage of catalogue, variants, localisation, currencies, sign-in, guest address, order review, images, negative scenarios; broader API queries. | `cron: '0 1 * * *'`. | Blocks nothing already merged; confirmed problems go to the final project. | Test owner, next working day. |
| `quarantine` | Tests quarantined under R-RETRY-05. | Nightly, separate job. | **Blocks nothing**; visible separately. | Owner of the test. |
| `scheduled_registration` | One `registration` scenario including sign-in to the new account. | Weekly `cron` removed after submission (R-STATE-02). | **Blocks nothing.** | Test owner, next working day. |
| `pre_submission` | `p1` tests (job `critical`) and, only with `confirm_order=true`, one `order_confirmation` test after `critical` succeeded. | Manual `workflow_dispatch` (R-STATE-03). | **Blocks only the submission decision** (6.5). | Project author. |
| `diagnostic` | Marked scenarios for a browser, locale, or data matrix; never `registration` or `order_confirmation`. | Manual, with a marker expression. | **Blocks nothing.** | Requester. |

Every run tests a versioned test-repository SHA; the pipeline never claims a link to an application commit or deployment.

**Roles:** in this solo project the author is test owner, result owner, and area owner. The reviewer is the instructor or a colleague when available, otherwise a self-review against 4.4 and 4.5. The instructor acts as Product Owner (6.5).

#### R-STATE rules: controlled state-changing exceptions

- **R-STATE-01:** Regular suites (`pr_smoke`, `nightly`, diagnostic) never create an account or order. No suite deliberately changes a product, price, or stock setting. Accepted side effects: a stock decrease of one unit per R-STATE-03 order (covered by `min_stock`) and the guest customer record and address PrestaShop stores during guest checkout. A guest record has no password and is not an account; its data are fictitious from `address_factory.py` with a unique `ps-guest-<UTC date>-<run_id>-<n>@example.com` email and are not cleaned up. Guest checkouts are limited to the listed scenarios.
- **R-STATE-02 – registration:** The single `registration` test is restricted to the `scheduled_registration` job, which requires the weekly schedule event (`cron: '0 6 * * 1'`, Monday 06:00 UTC). That cron entry was removed from the workflow after submission; no active trigger starts the job. The test uses a unique `ps-reg-<UTC date>-<run_id>@example.com` email. Success is verified through UI confirmation and sign-in, never through `customers`.
- **R-STATE-03 – order confirmation:** The single `order_confirmation` test runs only in the `order_confirmation` job of `pre_submission`, started exclusively by `workflow_dispatch` with `confirm_order=true`. It uses the dedicated account, an approved product that is not the last item in stock, and an offline payment, and calls `CheckoutPage.confirm_order()` only after a visible order-review assertion.
- **R-STATE-04 – exception isolation:** Both jobs have one worker. Registration has its own `concurrency` group `prestashop-registration`; order confirmation shares `prestashop-dedicated-account` with every job that signs in with the dedicated account (R-PAR-03). No PR, nightly or other scheduled run, fork, or manual parameter may start them (except `confirm_order`). They block no other suite. `registration_enabled` and `order_confirmation_enabled` enforce these conditions before the form is submitted.
- **R-STATE-05 – uncertain state:** After submission, the test is never retried automatically. A failure means `uncertain account state` or `uncertain order state`; the test owner (registration) or project author (order) verifies the state manually. The CI summary contains only the `run_id` and a safe statement that an account or order may exist.
- **R-STATE-06 – artifacts:** Both scenarios retain only a safe text summary (R-ART-02).

### 5.2 Test location, pipeline, and run configuration

All suites live in the independent test repository and run after a PR, schedule, or manual trigger. Application tests and deployment gates are only a recommendation (5.3). `TEST_ENV` has the single value `training`; manual runs do not accept arbitrary URLs.

Secrets are GitHub repository secrets (`PRESTASHOP_READ_API_KEY`, `STANDARD_CUSTOMER_EMAIL`, `STANDARD_CUSTOMER_PASSWORD`, optional webhooks); the CI token is `GITHUB_TOKEN` with the permissions in 4.7. Each job receives only the secrets it needs; the framework never prints them. No GitHub environment with reviewers is used (PR and scheduled runs must not wait), and no OIDC or external secret manager (neither the key nor the store account supports it). Fork PRs receive no secrets.

**Dedicated-account password rotation:** pause runs that use the account, change the password in the store, immediately replace `STANDARD_CUSTOMER_PASSWORD`, and run a manual sign-in smoke check before resuming. The password never appears in a ticket, report, or log.

### 5.3 Recommendation to the development team for application and deployment

The development team should add a post-deployment smoke gate in an environment it manages (availability, catalogue, one safe journey without order confirmation) that prevents promotion on failure and records application SHA, deployment ID, and environment; run unit and integration tests before deployment; and publish a testability contract (health endpoint, change notifications, `data-testid` selectors). Owner, environments, data, timeout, rollback rule, and secrets must be agreed first. These are recommendations, not properties of the current instance.

### 5.4 Flaky-test rule

#### R-RETRY rules: retry and flaky tests

- **R-RETRY-01 – no masking:** No test-level retry (`pytest-rerunfailures` is not used); the only automatic retry is the infrastructure retry under R-RETRY-02. `wait_for_timeout`, fixed delays, random repetition, and ignored failures are prohibited.
- **R-RETRY-02 – what may be retried:** Before retrying, the pipeline writes a sanitized retry classification to `run-metadata.json` (source job, HTTP/DNS/TLS signal, UI and `/api/` preflight results, runner availability). Retry-eligible are only: a lost runner with no test result; a DNS/TLS/connection failure; or `502`/`503`/`504` from the UI or `/api/` confirmed by the same preflight probe. Error-message text alone is insufficient. Assertion failures, timeouts waiting for application state, `4xx`, and test-code errors are never retried. `scripts/run_pytest_with_infra_retry.py` repeats the whole pytest invocation at most once and is never used in R-STATE jobs. After a lost runner, the result owner starts "Re-run failed jobs" manually and notes it in the CI run overview; with no test result there is no failure event to record under R-EVID-01.
- **R-RETRY-03 – visible retry:** A successful infrastructure retry passes the check with a visible metadata warning (test, failure type, first attempt, retry) and counts toward the flaky-test rules. The internal infrastructure retry stays within the same job attempt and creates no additional triage event; a GitHub "Re-run" creates a new `run_attempt` with its own events. A successful retry alone does not prove a flaky test: `flaky_state` is a separate decision (R-EVID-03).
- **R-RETRY-04 – first analysis:** The result owner (6.2) analyses the first failure, hands a likely product defect to the area owner, decides the category (`application`, `test`, `data`, `environment`, `infrastructure`), and records it under R-EVID-01.
- **R-RETRY-05 – quarantine:** A test confirmed as a false failure twice in 14 days or three times in the last 20 runs gets a fix within one working day and moves to the quarantine suite: a visible separate job, never a silent `skip` or `xfail`. It leaves blocking suites but keeps running and reporting.
- **R-RETRY-06 – return from quarantine:** After a reviewed fix and ten successful executions across at least five pipeline runs; a data or environment cause must also be confirmed as fixed.
- **R-RETRY-07 – move or delete:** Move a test to a lower level when UI only works around a rule verifiable by API; to nightly or diagnostic when its value does not justify PR frequency; delete it only with the area owner's approval when it no longer covers a valid requirement. Every decision links its ticket and test change and is recorded under R-EVID-02.

Repeated nightly failures followed by a morning success do not alone prove a race condition. Before quarantine, compare run time, `run-metadata.json`, UI/API availability, test data, safe summary, and permitted artifacts. The fix is an explicit wait for real state, data isolation, a scenario move, or a frequency change — never a fixed delay.

### 5.5 Performance, isolation, and parallelism

Jobs separate static checks, unit tests, read-only API tests (parallel via `pytest-xdist`), and UI tests (serial).

#### R-PAR rules: isolation, parallel execution, and time limits

- **R-PAR-01 – isolation:** Every test is repeatable in isolation with its own browser context and unique `run_id`, independent of test order, cookies, account, cart, or orders from previous runs. It opens `/en/` or `/cs/` explicitly. English is the default smoke language; Czech is verified separately.
- **R-PAR-02 – parallel execution:** UI tests on the shared instance run serially by default. Read-only API tests may run in parallel with `min(runner vCPU count, 4)` workers, as may UI tests that demonstrably share no state, account, cart, or product. Guest checkout stays serial; state-changing exceptions have one worker (R-STATE-04).
- **R-PAR-03 – dedicated account:** Never used concurrently by two runs. Every job that signs in with it belongs to the `concurrency` group `prestashop-dedicated-account` with `cancel-in-progress: false`; a newer pending job replaces an older one, which is visible as cancelled. `logged_in_customer` empties the server-side cart (4.2).
- **R-PAR-04 – shared data:** A test never assumes the last stock item. Before parallel execution, only approved-product prerequisites are verified through the read-only API; the pipeline never seeds or changes data.
- **R-PAR-05 – time limits:** Suite timeout, test timeout, and worker limit are versioned (4.7); exceeding them ends the job with a clear timeout. PR checks have a 10-minute budget and a hard 15-minute timeout; no UI scenario joins PR checks until PR-smoke p95 is back below 10 minutes.

Monitor queue time, job duration, retry rate, and failures by environment. When PR smoke exceeds its target, first move broad combinations to nightly or API level; a 40-minute run is a performance incident that leads to splitting jobs.

### 5.6 Failure reporting and artefacts

Every failure links to one CI run. Its summary distinguishes `application`, `test`, `data`, `environment`, and `infrastructure`; until analysed, it is `awaiting_analysis`, not an application defect. The summary of every failed job contains a reminder with `run_id` and `run_attempt` for the triage form (R-EVID-01).

| Artefact | Content and restriction | Location |
| --- | --- | --- |
| Test result and error | Name, step, assertion, stack trace, marker, attempt; redacted (R-ART-06). | Job summary, JUnit XML, HTML report (`pytest-html`). |
| Screenshot, video, sanitized network log | Only for permitted non-sensitive scenarios (R-ART-03 to R-ART-05). | Artifact of the UI job (public, R-ART-09). |
| Safe text summary | For sensitive scenarios instead of recordings (R-ART-02). | Job summary and report. |
| Run metadata | Start/end and duration, run URL, suite, markers, workers, browser version, outcome, environment `training` and sanitized base URL, test SHA and ref, retry classification. | `run-metadata.json` from `support/run_metadata.py`, job summary. |

Application SHA and deployment ID are not reported because they are unavailable. Retention and publication are defined in chapter 6.

## 6. Reporting strategy and automation-value management

A **detailed run report** answers "why did this test fail?" and stays in CI artifacts limited by R-ART. The **Allure Report 3 dashboard** answers "is the suite healthy over time?" with sanitized aggregated data and history. Grafana and a test-management tool are not introduced: they would add a server and access administration without improving failure analysis.

### 6.1 Tools, data source, and implementation rules

`allure-pytest` writes raw results to `allure-results/` alongside JUnit XML and `run-metadata.json`. The shared composite action `finish-test-job` uploads each job's raw results as an internal artifact `raw-allure-results-<job>` and the JUnit and metadata as `junit-metadata-<job>`; every upload runs only when both the reporting-policy step and the leak gate succeeded. When the leak gate fails or is skipped, nothing protected is uploaded and the job summary and log print no failed-test IDs, only their count and a "withheld" state. The live pytest output written to the job log before the leak gate is not covered by this rule; it is protected beforehand by safe test IDs checked at collection (R-ART-06). Raw Allure results are a CI artifact, which is public like every artifact (R-ART-09), never a non-public output. `publish-dashboard` downloads the raw results, sanitizes each job separately, and only then merges them.

`scripts/sanitize_allure_results.py` creates `allure-dashboard-results/` from a fail-closed allowlist (test name, stable test ID, suite, risk area, browser, environment `training`, status, duration, retry count, test SHA, run times, trigger, failure classification, CI-run link); it drops unknown fields, removes query strings, and replaces known secrets with `[REDACTED]`. Unit tests contain positive and negative samples. `scripts/check_published_report.py` then scans the output for secret values and patterns (`Authorization`, `Bearer`, `password`, `cookie`, `token`, `storage_state`) as a second layer.

`publish-dashboard` restores `dashboard-history/` from `gh-pages`, generates the report with the pinned Allure Report 3 CLI (Node.js from `.nvmrc`, `npm ci`, `npx allure generate`), prunes history by the policy retention, builds `metrics.html` (6.3), and publishes atomically to `gh-pages` (`contents: write`, `concurrency: gh-pages`). GitHub Pages serves the `gh-pages` branch; the workflow has no separate deploy step, so after a change to publication the author checks that the public `metrics.html` shows the new "Generated" time. Test jobs do not need Node.js. The README describes the local preview.

#### R-REP rules: reporting policy and publication

- **R-REP-01 – single source:** `config/reporting_policy.py` is the single source of reporting rules. For every suite it contains its key, JUnit/metadata and detailed-artifact retention, permitted Playwright artifact types, history retention, notification mode (`never`, `on_failure`, `always`), and target channels. `scripts/export_reporting_policy.py --suite <suite>` writes the values to `GITHUB_OUTPUT`; workflows and composite actions read `retention-days` from that output and contain no duplicated retention or notification decisions. Values per suite are in 6.2.
- **R-REP-02 – publication:** Only allowlisted output that passed `check_published_report.py` is published to `gh-pages`: the sanitized dashboard, `dashboard-history/` (including per-suite `failure-events.jsonl`), `metrics.html`, and `dashboard-metrics.json`. Never raw results, CI artifacts, or attachments. A finding fails the publish job. (The `pre-submission/` folder is allowlisted for a later Product Owner summary, see 6.5.)
- **R-REP-03 – history:** History is stored per suite in `dashboard-history/<suite>/history.jsonl`; suites never mix. The diagnostic suite creates no dashboard record.
- **R-REP-04 – notification content:** Suite name, outcome, count of new/repeated failures, link to the CI run (for the Product Owner only the public summary), and the next step. Never account names, parameterized URLs, error messages, screenshots, or attachments.
- **R-REP-05 – channels:** `project-private-test-alerts` serves the team; `eshop-stakeholders` only the `pre_submission` summary. Webhooks `TEAMS_WEBHOOK_URL` or `SLACK_WEBHOOK_URL` and `STAKEHOLDER_WEBHOOK_URL` are optional; without one, the workflow writes the same safe CI summary without sending. In this version no message is sent (6.5, "Not implemented in this version"); the policy values exist and the CI job summary is the only channel.

### 6.2 Reporting by run type

This table specifies `config/reporting_policy.py` (R-REP-01).

| Policy key | Report / dashboard | Artifacts on failure | Retention (metadata+JUnit / detailed / history) | Notification | Initial triage |
| --- | --- | --- | --- | --- | --- |
| `pr_smoke` | Summary, HTML report, dashboard record | R-ART-03/04 | 30 / 7 / 180 days | `never` (red check and PR link) | PR author during working hours |
| `nightly` | HTML report, dashboard with history and trend | R-ART-03/04 | 90 / 14 / 180 days | `on_failure` to `project-private-test-alerts`, only for new or repeated failures | Test owner, next working day |
| `quarantine` | Separate summary, report, and dashboard record | As `nightly` | As `nightly` | `never` | Test owner in the weekly quarantine review |
| `diagnostic` | Summary and HTML report; no dashboard | R-ART-03/04 | 30 / 7 / – | `never` | Requester |
| `scheduled_registration` | Summary, HTML report, separate dashboard record | Safe text summary only (R-ART-02) | 90 / 14 / 180 days | `on_failure` to `project-private-test-alerts` | Test owner, next working day; R-STATE-05 |
| `pre_submission` | Summary and HTML report, dashboard record; the submission decision follows the 6.5 checklist | `critical` job as `nightly`; `order_confirmation` safe text summary only, no detailed report | 180 / 30 / 180 days | `always`: one message to the author and one to `eshop-stakeholders` (not sent in this version, 6.5) | Project author immediately; R-STATE-05 after order submission |

All outputs are public (R-ART-09). JUnit XML and metadata are retained for the period above whenever they were uploaded, i.e. after a passed leak gate (6.1). Triage categories are the same for all suites: `application`, `test`, `data`, `environment`, `infrastructure`, or `awaiting_analysis`.

### 6.3 Metrics and Allure dashboard

Allure Report 3 shows run history, status changes, retries, and test durations without a server. Custom aggregates are built by `scripts/build_dashboard_metrics.py` into `dashboard-metrics.json` and `metrics.html`, linked from the README and the dashboard. Triage metrics count **counted records of the last 30 days**: records paired with a stored failure event, plus explicit `backfill` records. The false-failure rate is limited to `pr_smoke` and `nightly` and has its own pairing rule (table below); the other triage metrics state the suites they cover. Every metric shows its coverage next to the value (assessed / unknown, classified, with / without times, triaged / within deadline), and failed tests without a complete identity or `t0` are shown separately, never silently dropped; **zero and unknown are never mixed**: without usable data a metric shows "insufficient data", and when evidence cannot be read it shows "evidence unavailable".

**Failure event and t0.** A failure event is one failed test identified by `run_id + run_attempt + job + junit_id` (JUnit `classname::name`). Its `t0` is the end of the pytest invocation of that job attempt (`finished_at` in `run-metadata.json`). The **triage deadline** is 23:59:59 Europe/Prague on the next working day (Monday–Friday; public holidays are ignored) after `t0`.

| Metric | Definition | Target and action | Reviewed by |
| --- | --- | --- | --- |
| PR smoke feedback time | `pipeline_finished_at − pipeline_started_at` of `pr_smoke` runs (last, median, max, trend). | Within 10 minutes; above that, move broad combinations to API/nightly; above 15 minutes the run is red (R-PAR-05). | PR author immediately; test owner per sprint. |
| Confirmed false-failure rate | Records with `false_signal: confirmed` / all test executions in the `pr_smoke` and `nightly` history entries generated in the last 30 days. **A failure counts only when its own test execution is included in that denominator for the same period and suites:** each new failure event stores the `history_uuid` of the Allure history entry generated by the same publication and the `history_result_id` of its failed execution in that entry (Allure 3 history item `id` = md5 of the result `uuid`). The record counts only while that entry is among the denominator's entries and the entry contains that failed execution. Backfill records, events whose execution is not in a history entry, and events published before 3.1 are shown as "outside the denominator", never in the rate. Shown only when at least one assessed record (`false_signal` ≠ `unknown`) is in the denominator. | Below 2 % monthly; recurring false failures follow R-RETRY-05. | Test owner after a nightly failure and monthly. |
| Failures attributed to the application | Count of paired records with category `application`, by priority and suite (not unique defects). Shown as "N of X classified" only when X > 0. | A confirmed critical application failure blocks submission and gets a ticket (6.5). | Project author after each confirmed failure. |
| Time to first triage | `decided_at − t0` (median, max) for records with both values known; the count of records without times is shown. | Classification by the triage deadline; otherwise review report readability and artifact availability. | Test owner after every failure. |
| Overdue untriaged failures | Assessable failure events (stored events with a complete identity and known `t0`) without a record whose deadline has passed. Shown with the counts of assessable events, triaged events, and events within the deadline. Without any assessable event the metric shows "insufficient data", even when history exists; failed tests without identity or `t0` are listed separately, so 0 means "nothing overdue among assessable events", not "all failures assessed". | 0; an overdue critical failure means "do not submit" (6.5). | Project author monthly and before `pre_submission`. |
| Maintenance cost | Per month: records, minutes, and decisions from `data/maintenance-records.jsonl` (last 12 months). | If maintenance persistently outweighs value, fix, move, or remove the test (R-RETRY-07). | Project author in retrospective; Product Owner at submission. |

#### R-EVID rules: triage and maintenance evidence

- **R-EVID-01 – triage:** The result owner (6.2) records the first decision for a failure event by the triage deadline (6.3) through `.github/workflows/record-triage.yml`. Mode `list` (`contents: read`, `actions: read`) shows, for each published test job of one run attempt, whether tests failed, passed, did not run, or cannot be verified, with pytest and leak-gate results separately, and lists failed tests by JUnit `classname::name`; unavailable results are never shown as passed. Mode `record` (`contents: write`, `actions: read`, `concurrency: evidence`) runs `scripts/record_triage.py`, which verifies that the event exists exactly once, rejects duplicates and unsafe values, and appends one line to `triage-records.jsonl` on the unprotected `evidence` branch (created by the first record). It does not open a PR, because a PR opened with `GITHUB_TOKEN` triggers no workflows. Identity comes from the `junit-metadata-<job>` artifact (uploaded only after a passed leak gate); for older history, an unambiguous job log may be used, but it never provides `t0`. A case whose cause is still undecided is not recorded and stays `awaiting_analysis`. The `ci-triage` agent may propose a decision from local sanitized inputs; the tester decides and records it.
- **R-EVID-02 – maintenance:** The PR author who fixes, moves, removes, or after analysis explicitly keeps a test adds a record in the same PR with `python -m scripts.record_maintenance --junit-id '<classname>::<name>' --minutes <n> --decision fixed|moved|removed|kept [--month YYYY-MM]`, which appends to `data/maintenance-records.jsonl`. The PR template contains the checkbox "test change has a maintenance record"; the reviewer checks it.
- **R-EVID-03 – permitted fields:** A triage record contains only `run_id`, `run_attempt`, `job`, `suite` (derived from the job), `junit_id`, `category` (`application`, `test`, `data`, `environment`, `infrastructure`), `flaky_state` (`flaky`, `not_flaky`, `unknown`), `false_signal` (`confirmed`, `not_false`, `unknown`), optional `decided_at` (UTC, `t0 ≤ decided_at ≤ recorded_at`), `recorded_at`, `t0` (null only for log-based history), and `backfill`. A confirmed false signal is a separate conscious decision, never derived from category or flakiness. A maintenance record contains only `month`, `junit_id`, `minutes` (1–6000), and `decision`. Both scripts reject unknown fields, emails, URLs, error text, and personal data.
- **R-EVID-04 – completeness check:** `publish-dashboard` stores the failure events of each run in `dashboard-history/<suite>/failure-events.jsonl`, reads `triage-records.jsonl` from the public `evidence` branch without extra permissions, and computes the 6.3 metrics. The evidence state is shown as loaded, empty, or unavailable; records without a matching event are only counted, except `backfill` records, whose event was verified from the job log when they were recorded (R-EVID-01): these enter the counts and coverage of 6.3 (failures attributed to the application) and time to first triage only when they have `t0`, but never the confirmed false-failure rate (shown as "outside the denominator") or overdue failures. Only aggregates are published, never individual records. The project author reviews overdue failures monthly and before `pre_submission`; an untriaged critical failure means "do not submit" (6.5).

### 6.4 Sensitive data, access, and retention

Secrets: the API key, dedicated-account password, CI token, webhook URLs, cookies, session tokens, and `storage_state`. Personal or sensitive test data: the dedicated-account email, registration email, birth date, address, postcode, and any other customer's data, including data of other course participants on the shared instance. Retention per suite is in 6.2.

#### R-ART rules: artifacts, sensitive data, and access

| ID | Leak source | Mandatory control |
| --- | --- | --- |
| R-ART-01 | Recording artifacts in general | Screenshot, video, trace, and network recording are globally `off` in `config/settings.py` and `pytest.ini`. Tests with `login`, `registration`, `account`, `checkout`, and `order_confirmation` markers require `sensitive_artifacts_disabled`, which creates a context without recording before navigation; never rely on later sanitization. |
| R-ART-02 | Sensitive scenarios | Instead of recordings, a safe text summary: named step, status, anonymized URL, and `run_id`. |
| R-ART-03 | Non-sensitive scenarios | Only `non_sensitive_failure_artifacts` may enable screenshot, video, DOM snapshot, console log, and sanitized network log before navigation for `catalog` or `cart`. Retained only for a failed test or retry as a public CI artifact (R-ART-09). |
| R-ART-04 | Playwright trace | Not retained or uploaded while the repository is public. If it becomes private, trace may be uploaded only for R-ART-03 scenarios after a tested script inspects the archive for bodies, headers, cookies, secrets, and personal data; without it, no upload. |
| R-ART-05 | Network/browser logs, HAR, API diagnostics | No bodies or headers. Only method, endpoint without query, status, timing, and error type. Drop `Authorization`, `Cookie`, `Set-Cookie`, and secrets before writing. |
| R-ART-06 | Pytest parameters, test IDs, Allure titles, steps, assertion messages, exceptions | No email, password, token, or address; use non-personal aliases such as `dedicated-customer` and safe `ids=`. Allure `MASKED` is insufficient because raw results keep the value. The leak gate checks run outputs before any upload. |
| R-ART-07 | `storage_state`, cookies, local browser files | Never committed, attached, uploaded, or cached. `.gitignore` covers `storage_state/`, `playwright/.auth/`, `allure-results/`, `allure-report/`, `test-results/`, `playwright-report/`, traces, videos, and screenshots. |
| R-ART-08 | API responses and shared-instance data | No XML/JSON responses, DOM snapshots, or attachments in any published output (R-REP-02). `customers` is restricted by R-API-04. |
| R-ART-09 | Public repository | Anyone can read logs and summaries and download artifacts, so everything a workflow writes must be safe to publish: sensitive scenarios only produce the safe summary; catalogue and cart artifacts show only public pages without a signed-in user; no trace; secrets masked and never printed. An unguessable URL is not access control. |

### 6.5 Application state and submission decision

The manual `pre_submission` suite is this project's release-verification equivalent (not an e-shop release). It runs the `p1` tests (job `critical`) and, only when started with `confirm_order=true`, the single `order_confirmation` test after `critical` succeeded (R-STATE-03). The submission decision is a **manual checklist of the project author**; no script computes it.

**Checklist.** Critical results are verified **directly in the relevant CI runs** (job results and JUnit of the run); the dashboard and `metrics.html` are only a supplement, because they are aggregated and may omit unpublished or withheld results (6.1).

1. `pre_submission` job `critical` on the tested SHA passed.
2. Mandatory runs exist: green `pr_smoke` on the tested SHA and `nightly` no older than 24 hours.
3. Every failure of these runs has a triage record (R-EVID-01) or is shown as `awaiting_analysis`; no critical failure is left unclassified, and `metrics.html` shows no overdue critical failure.
4. No confirmed critical application defect is open.
5. Order journey: "passed" only when the `order_confirmation` job ran and passed. If it did not run (`confirm_order=false` or not started), the result is **"not verified"**, never "passed". A test that ran and failed or ended with an unclear result is not "not verified" but a failure under item 3.

**Decision.** **"Submit"** requires items 1–5 met, with the order journey passed. **"Submit with reservations"** requires a visible non-blocking risk and its justification; when the order journey is "not verified", it is allowed **only when the mandatory checks (items 1–4) passed and no critical failure remains unassessed**, and the summary names "order confirmation not verified" as the risk with its reason. **"Do not submit"** applies to a failed critical suite, a confirmed critical application defect, a missing mandatory run, an untriaged critical failure, or a failed or unclear `order_confirmation` result. The final decision is the project author's; the summary for the e-shop Product Owner (the instructor during the course) contains the decision, date and test SHA, status of the chapter 3 critical areas (passed / failed / not verified), open risks by category, and untested areas (external payments and email, full account scope, unverified shipping/payment combinations, quarantined scenarios), without error messages, account names, parameterized URLs, or attachments.

**Not implemented in this version** (the single list; other sections refer here): `scripts/evaluate_pre_submission.py` (automatic recommendation), selection of scenarios changed since the last successful `pre_submission`, the published Product Owner summary under `pre-submission/`, and notification sending under R-REP-04/05. Until they exist, the checklist above applies and the summary is handed over by the author.

## Appendix A: Current application state and open findings

Observations from manual exploration in October–December 2026. Not a confirmed defect list; update it when the application changes. Baseline values are stored in `data/` (R-PRE-03).

| Area | Observation | Impact |
| --- | --- | --- |
| Language and currency | Default `/en/`, Czech at `/cs/`; language persisted in a regular profile even after clearing cookies. Currencies CZK, EUR, USD. Price format depends on language (`€1.43` vs `1,43 €`, `Kč34.75` vs `34,75 Kč`). | Explicit locale in an isolated context (R-PAR-01); formats in `locale-expectations.json`. |
| Catalogue and product detail | Categories, search, details, variants, discounts, and cart work; product images display. Sweater has sizes (price independent of size), poster has dimensions (price depends on them), mug has none. UI does not show stock. Sweater slug differs from its name. T-shirt and sweater show −20 %. Snapshot 27 Nov 2026: sweater Kč43.44 → Kč34.75, €1.79 → €1.43, $1.97 → $1.58; mug Kč14.40, €0.59, $0.65. URLs contain `id_product-id_product_attribute`. The poster description belongs to another product; the manufacturer logo did not load on 30 Nov 2026. | Dataset with one product with a discounted combination and one without; URL IDs only for API pairing and navigation; slug and description are not oracles; image check covers product images only. |
| Localisation | The Czech UI contains untranslated English text (categories, info blocks, carrier names, reassurance blocks). | Translation completeness is a separate scope; automate only predefined critical texts. |
| Registration | Birth date format `MM/DD/YYYY`; other formats rejected. Several consents validated at once. Registration with `example.com` works without email confirmation. | Positive and negative validation scenarios; confirm acceptance criteria. |
| Address | The state selector appears before the country selector; postcode depends on the country. Czech postcode must be `NNN NN` (`11000` rejected); state is required only for the US. Consents are HTML5 `required` fields. | Cover country/state/postcode dependencies in address tests. |
| Checkout and payment | 27 Nov 2026, Czech address: "Click and collect" (free) and "My carrier" (Kč8.47 / 0,35 € / 0,38 $ tax incl.); payment by check (payee `TEST_DO_NOT_PAY`), bank wire, cash on delivery; same for EN+CZK guest and registered and CS+EUR/USD. US: only "My carrier", prices without tax, no payment method. FR: both carriers, no payment method. UK: no carrier. PLACE ORDER requires accepting the terms. No test payment gateway. | Only a Czech address can complete an order. US, FR, and UK are negative scenarios. Tax inclusion depends on country; record subtotal and shipping per country. |
| Customer account | Profile, addresses, order history, credit slips, wishlists, GDPR data, notifications. | Only registration and dedicated-account sign-in are in scope. |
| Shared environment | Shared with other participants; no reset, no cleanup of users or orders, no further planned changes (image repair was the last intervention). | No shared-data changes; R-STATE only. Each R-STATE-03 order lowers stock by one (`min_stock`). |
| Environment incident | Since 4 Dec 2026 an incident of the test environment has been reported. It is likely related to the HTTP 403 responses from `GET /api/` observed in CI runs; the cause is unconfirmed. | `environment` is only a working hypothesis; each failure is still classified individually under R-EVID-01. The retry rules do not change (403 is never retried, R-RETRY-02). |
| Webservice API | Observed during manual exploration (Oct–Nov 2026): `GET /api/` returned 200, GET only; since the environment incident above, CI runs have also recorded 403. Resources: `carriers`, `categories`, `combinations`, `countries`, `currencies`, `customers`, `manufacturers`, `product_option_values`, `product_options`, `products`, `search`, `stock_availables`. | API tests under R-API; `customers` excluded (R-API-04). |
| Product and stock API | `products` returns active state, price, and localised names. 27 Nov 2026 stock: sweater 2094 (combinations 9/10/11/12 = 1194/300/300/300), poster 1498, mug 253; the `id_product_attribute = 0` row is the sum. `out_of_stock = 2` everywhere. | `product_in_stock` verifies product and variant; behaviour at zero stock is unknown, so `min_stock` stays. |
| Checkout network | HAR confirmed the guest journey through confirmation; shipping and variant-group IDs changed between runs. Three reassurance SVG icons fail; reassurance blocks show placeholder text. | No internal IDs as selectors or expectations; icon and placeholder findings are non-blocking. |
