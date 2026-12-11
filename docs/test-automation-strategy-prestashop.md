# Test Automation Strategy: PrestaShop TESENA

**Version:** 2.3  
**Date:** 2026-12-11  
**Application under test:** [PrestaShop TESENA](https://prestashop.tesena.com/)  
**Purpose:** Test automation strategy for a training e-commerce instance. It defines risks, priorities, framework, CI/CD, and reporting, and also serves as the binding brief for implementing the test repository.

## How to read this document

Chapters 1–3 answer why, what, at which level, and how often to automate. Chapters 4–6 describe the framework, CI/CD, and reporting and serve as the brief for implementing the test repository. Findings from manual exploration of the application are in [Appendix A](#appendix-a-current-application-state-and-open-findings).

| Role | What they need | Where to find it |
| --- | --- | --- |
| E-shop Product Owner (represented by the instructor during the course) | Status of critical purchase journeys and the submission recommendation | Context, chapter 3, 6.5 |
| Project author | Scope, priorities, metrics, and the submission decision | Chapters 2, 3, 6.3, and 6.5 |
| Test owner | Suites, triage, flaky tests, and metrics | 5.1, 5.4, 6.2, and 6.3 |
| PR author and reviewer | Code and test-design rules, process after a test failure | 4.4, 4.5, 5.6, and R-EVID |
| E-shop development team | Recommendations for the application and deployment | 5.3 |
| AI agent building the repository | Structure, configuration, and binding rules | Chapters 4–6 and the rule index below |

### Binding rule index

Every binding rule is stated in exactly one place and has an ID. Other chapters only reference it; in case of conflict, the wording in the home section prevails. `AGENTS.md`, code comments, and code review reference the same IDs.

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

This is a PrestaShop training instance, not a production store. The strategy covers safely automatable customer-facing features: catalogue and search, product details and variants, cart, prices and discounts, language and currency, checkout through order review before confirmation, and one controlled order-completion journey using the project's own dedicated account (R-STATE). Performance, load, security, accessibility, and mobile-device testing are out of scope.

The strategy uses Python, pytest, and Playwright for Python for UI automation. Neither source code nor an application repository, its CI/CD information, or a dedicated test environment is available. The work is limited to an independent test repository, the store URL, PrestaShop Webservice documentation, and a read-only API key. The application is confirmed to be PrestaShop 8 and a shared test instance. The instructor confirmed that no further store changes or environment reset are planned during the course; users and orders will remain. Business rules for prices, taxes, exchange rates, payments, and shipping are not available; expected values therefore come from a recorded baseline (R-PRE-03). By agreement with the instructor, the test repository is public on a free GitHub account (section 4.7, R-ART-09).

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

| Source | Status | Intended use |
| --- | --- | --- |
| Public application: [prestashop.tesena.com](https://prestashop.tesena.com/) | Available | Explore user flows, map application areas, verify visible labels/navigation, and identify candidates for stable selectors. |
| Notes and screenshots from manual exploration | Available | Source for Appendix A, risk analysis, and selection of representative scenarios. |
| User stories, acceptance criteria, and business rules | Missing | Required to define expected behaviour for pricing, discounts, stock, delivery, checkout, account functions, and localisation. Until available, tests cover only observable behaviour against a recorded baseline (R-PRE-03). |
| Source code, application repository, architecture information, and change history | Unavailable | They are neither available nor required for this assignment. Unit, integration, and application CI pipelines cannot be proposed or run; the strategy covers only the independent test repository, UI, and permitted read-only API. |
| PrestaShop 8 Webservice API documentation and read-only access key | Available and verified | PrestaShop 8 documentation is the primary reference for the Webservice at `/api/`, resources, schemas, and queries. The authenticated root confirmed GET-only access to catalogue, stock, and reference resources. Usage rules are defined in R-API. |
| Existing manual test cases and defect history | Missing | Would identify real regressions, critical combinations, and high-defect areas. |
| Usage analytics, production incidents, and customer support data | Missing | In a production project, these confirm flow frequency and business impact. For this training instance, they are replaced by explicit assumptions. |
| Test environment, test accounts, and test-data rules | Partially available | A shared test instance with no planned changes or reset; users and orders will not be cleaned. The dedicated account for repeated sign-in exists; registration is a controlled exception (R-STATE). The smoke-test product is the sweater (product 2, combination 9); prices and stock are in Appendix A (R-PRE). |
| External-dependency information: payment, delivery, email | Missing | Determines whether sandbox or mocks are required, or whether a dependency must be verified outside a full end-to-end flow. |
| Logs, reports, and browser network access (HAR) | Partially available | Browser DevTools/HAR can support exploration. Application and server logs are needed for efficient CI failure analysis. |

### Information to obtain before implementation

1. Do not plan an instance reset or user/order cleanup during the course: the instructor confirmed that they will remain. Only the two controlled exceptions under R-STATE may therefore change state.
2. Creating products, setting stock, creating accounts, and removing test data still require a separate approved mechanism; the read-only API does not allow it (R-API).
3. Explore the purchase journey through order review before confirmation and, for each combination of currency and address country, record the shipping and payment methods actually offered as a baseline (R-PRE-03), together with network calls and dependencies. **Done on 27 Nov 2026** with a Czech address for the English UI with CZK (guest and registered customer) and the Czech UI with EUR and USD, plus US, FR, and UK addresses (Appendix A). This covers the chapter 3 representative combinations. Only then extend the checkout matrix with further combinations.
4. Determine whether there is a channel for announcing instance changes and whether stable UI identifiers such as `data-testid` can ever be requested. Until then, use the most stable existing attributes rather than ordering or localised text.

## 2. Five Test Automation Architect decisions

### 2.1 Why automate?

Automation should detect regressions quickly and repeatedly in the journey that lets a customer find a product, understand its price, add the correct variant to the cart, and reach order review before confirmation. The value is not the number of scripts; it is a timely answer to: **does the safely verifiable part of the purchase journey still work?**

Automation should also reduce repetitive manual verification across languages and currencies, shorten the time between a test-code change and finding a defect, and provide evidence for test-code merge decisions.

### 2.2 What should and should not be automated?

Initially automate stable, frequently used, business-critical flows: product discovery, product variants, cart, price/currency, guest address entry, and payment-availability rules through order review. Alongside a small UI suite of representative scenarios, use the read-only API for fast checks of available catalogue data and consistency of selected values. This is not exhaustive catalogue or combination coverage.

Do not initially automate:

- subjective assessment of visual quality, text readability, and overall UX; use manual/exploratory testing or, where appropriate, accessibility testing,
- one-off marketing-banner content and frequently changing visual details,
- every combination of filters, products, sizes, and colours through UI; if available API resources support it, data combinations are better covered by read-only API tests,
- real card charging, email delivery, or other uncontrolled external services without a sandbox or mock; the training instance offers offline payment methods but no verified test payment gateway,
- broad automation of account features—order history, credit slips, wishlists, GDPR data, and notifications; controlled registration and sign-in using the dedicated account remain in scope.

Blocking automation on this instance may cover only an unchanged test product and a customer journey without account or order creation. Registration and order confirmation are non-blocking controlled exceptions under R-STATE. If stable-product prerequisites are not met, the test fails clearly as a data or environment issue (R-PRE) rather than creating a false negative.

### 2.3 At which test level?

Use the **lowest suitable test level**:

| Level | Role in this strategy |
| --- | --- |
| Unit | Out of scope for the application: its source code and repository are unavailable. Unit tests exist only for helper scripts of the test repository. |
| API / integration | The read-only API is preferred for reading and checking products, variants, stock availability, categories, currencies, and any additional resources actually exposed to the key. It is faster and less fragile than UI. It cannot create or clean up data, change stock, or fully verify cart-calculation rules unless the required API resource and business context are available. |
| UI end-to-end | A small number of flows proving the real customer interface works: find a product, choose a variant, add it to the cart, then let a guest or signed-in dedicated user with valid scenario data select an offline payment method and verify order review before confirmation. Registration and order confirmation are verified only by the R-STATE exceptions. |
| Manual / exploratory | New or unclear behaviour, visual quality, localisation quality, usability, cross-device behaviour, and uncontrolled external integrations. This currently includes incomplete Czech translations and analysing behaviour changes between updates of the training instance. |

Because source access is unavailable but a read-only API is available, combine a small UI smoke suite with fast API checks of available data in the independent test repository. Move recurring catalogue-data combinations to API where they can be verified without writes; UI remains the source of truth for customer journeys, presentation, and interaction.

### 2.4 How often should tests run?

| Suite | When it runs | Purpose |
| --- | --- | --- |
| PR smoke and fast API tests | Every test-repository pull request; target within 10 minutes | Catch customer-journey, data, or test-code regressions quickly. It cannot block a merge in the unknown application repository. |
| Nightly regression | Every night at 01:00 UTC (02:00 CET, 03:00 CEST) | Detect broader regressions without extending the PR pipeline. |
| Quarantine suite | Every night together with the nightly regression | Keep quarantined tests running and visible without blocking anything (R-RETRY-05). |
| Scheduled registration validation (`scheduled_registration`) | Once a week (Monday 06:00 UTC) until the project author disables the schedule after submission | Verify registration without manual work and with a predictable number of persistent accounts. |
| Pre-submission check (`pre_submission`) | Manually before project submission | Confirm the complete E2E journey including order confirmation; this is not a store release. |
| Diagnostic suite | On demand | Targeted analysis of a specific browser, locale, or data matrix. |

Suite contents, triggers, blocking, and result owners are defined in section 5.1. There is no application pull-request workflow or deployment pipeline available, so suites do not derive from store deployment. “Rerun until green” must not hide an unstable test (R-RETRY).

### 2.5 How will we know automation works?

Success is measured by value to the team, not by test count. The values below are initial targets; after tests are introduced, the team revises them based on actual pipeline duration, environment stability, and required feedback speed. Data source, display location, responsible person, and action for every metric are defined in section 6.3.

| Metric | Initial target |
| --- | --- |
| PR smoke feedback time | Result within 10 minutes of starting; trend reviewed each sprint. |
| Test stability | Confirmed false-failure rate below 2% per month (confirmed false failures divided by all test executions in `pr_smoke` and `nightly`); every recurring false failure has a recorded cause and owner. |
| Regressions found | Number of confirmed application defects found by automation before submission, by priority. An escaped-regression metric is not used because no production data exists. |
| Failure-analysis time | Cause classification (application / test / data / environment / infrastructure) by the next working day at the latest. |
| Maintenance cost | Time spent fixing tests is lower than time saved on manual regression; otherwise the test is simplified, moved down a level, or removed. |
| Team confidence | Results are actually used for test-code merge and project-submission decisions; validated in retrospectives. |

Review strategy scope regularly against application changes, discovered defects, and available sources; add a test only when it covers a clear risk and its value exceeds maintenance cost.

## 3. Key areas selected for automation

| Risk area | Representative scenario | Priority | Why automate | Automate? / prerequisites | Test level | Execution frequency |
| --- | --- | --- | --- | --- | --- | --- |
| Purchase flow and cart | A customer adds an available selected product variant to the cart, and the summary shows the correct product, quantity, and price. | 1 – critical | A failure directly prevents purchase or creates an incorrect order and affects both customers and revenue. | **Yes.** Stable product with an available variant, isolated/empty cart, and known price (R-PRE). Clean up the cart after execution. | UI E2E happy path; read-only API verifies product, variant, and stock prerequisites. | UI smoke and API data check on every test-repository PR. |
| Price, discount, language, and currency | Switching between CZK, EUR, and USD displays the correct symbol, amount, and total on product detail, cart, and checkout consistently; English and Czech UI show the corresponding text without changing the business calculation. | 1 – critical | Incorrect price or currency is a financial, legal, and reputational risk. A faulty localisation/currency combination can confuse customers or change available purchase options. | **Yes.** Expected prices per currency and any product discount come from the recorded baseline (R-PRE-03); use stable data. UI covers representative `/en/` + CZK, `/cs/` + EUR, and `/cs/` + USD combinations with a Czech address (each currency and each language at least once), not every combination in every PR. | UI covers representative combinations; API verifies the currency configuration and the active state of the approved product; prices and product discounts are verified only in the UI against the baseline, because the API `price` excludes tax (R-API-05) and the key does not expose the `specific_prices` resource with discounts (R-API-03). | API data checks on every PR; UI nightly and before submission. |
| Checkout, payment, and mandatory consents | An English guest switches currency and enters a Czech address, then verifies an available offline payment and mandatory consents through order review; the dedicated user confirms an order in a controlled journey. | 1 – critical | A payment or consent defect can block purchase. A confirmed order creates persistent data, so it is verified in only one controlled suite. | **Yes.** Do not use dynamic shipping or variant-group identifiers. Use pairwise/risk-based coverage for broader regression, not a full Cartesian product. Order confirmation only under R-STATE-03. | UI E2E flow up to order review in nightly coverage; one complete offline-payment UI E2E journey in the pre-submission check. | Order review nightly; order confirmation only in `pre_submission`. |
| Catalogue, search, and product images | Customer searches for “Hummingbird”, opens the result, and sees a product image on both the product card and detail page. | 2 – high | If customers cannot find or see a product, trust and purchase ability decrease. Images are currently displayed. | **Yes, separately from the blocking smoke suite.** Known stable products, synchronised index, and available test media files. | UI scenario for search and image; API check of product existence. Do not assume a separate API resource for image checks because one has not been confirmed. | API data checks on every PR; UI nightly. |
| Registration, sign-in, and guest-address validation | A new user registers with a valid `MM/DD/YYYY` birth date; the dedicated user signs in. A guest enters invalid or incomplete address data and the form reports country/state/postcode dependencies and missing mandatory consents. The positive checkout journey belongs to the critical checkout area above. | 2 – high | Faulty validation can block registration or checkout. Exploration identified birth-date format sensitivity, mandatory-consent validation, and country/state/postcode dependencies. | **Yes, without order confirmation.** Registration creates a persistent account, so it runs only under R-STATE-02; sign-in using the dedicated account may run nightly. | UI for registration, sign-in, and address validation; API reads only confirmed reference country data when required by a scenario. | Registration weekly under R-STATE-02; sign-in and address validation nightly; API reference-data checks on every PR. |

The implementation order of these areas is defined in section 4.6.

## 4. Basic test automation framework structure

This chapter builds on the selected risks. It describes the target framework for UI tests in Python, pytest, and Playwright for Python, and for read-only API tests against PrestaShop Webservice. The supplied key may only read permitted resources, so the API verifies data and prerequisites but never creates, changes, or cleans up application data. Here, a data factory only generates local input data for UI tests.

The core principle is to separate the business intent of a test from technical details. A test states which risk it verifies. A page object knows how to interact with a page. A fixture prepares the initial state and cleans up only state with a confirmed safe process. Configuration decides which environment the run targets.

### 4.1 Project structure and responsibilities

```text
prestashop-test-automation/
├── tests/
│   ├── ui/
│   │   ├── test_catalog_search.py
│   │   ├── test_cart.py
│   │   ├── test_checkout.py
│   │   ├── test_order_confirmation.py
│   │   ├── test_registration.py
│   │   └── test_localization_currency.py
│   ├── api/
│   │   ├── test_webservice_access.py
│   │   ├── test_products_api.py
│   │   ├── test_catalog_api.py
│   │   └── test_reference_data_api.py
│   └── unit/
│       ├── test_data_schemas.py
│       └── test_sanitize_allure_results.py
├── pages/
│   ├── components/
│   │   ├── header_component.py
│   │   ├── product_card_component.py
│   │   └── cart_item_component.py
│   ├── home_page.py
│   ├── search_results_page.py
│   ├── product_detail_page.py
│   ├── cart_page.py
│   ├── checkout_page.py
│   ├── login_page.py
│   └── registration_page.py
├── flows/
│   ├── checkout_flow.py
│   └── cart_flow.py
├── fixtures/
│   ├── app_fixtures.py
│   ├── customer_fixtures.py
│   ├── cart_fixtures.py
│   └── locale_fixtures.py
├── clients/
│   └── prestashop_webservice_client.py
├── data/
│   ├── schemas/
│   ├── products.json
│   ├── catalog.json
│   ├── checkout-scenarios.json
│   ├── locale-expectations.json
│   └── maintenance-records.jsonl
├── factories/
│   ├── address_factory.py
│   └── customer_factory.py
├── config/
│   ├── environments.py
│   ├── reporting_policy.py
│   └── settings.py
├── scripts/
│   ├── build_dashboard_metrics.py
│   ├── check_published_report.py
│   ├── evaluate_pre_submission.py
│   ├── export_reporting_policy.py
│   ├── prune_allure_history.py
│   ├── record_maintenance.py
│   ├── record_triage.py
│   ├── run_pytest_with_infra_retry.py
│   └── sanitize_allure_results.py
├── support/
│   ├── cleanup.py
│   ├── ids.py
│   ├── money.py
│   └── run_metadata.py
├── i18n/
│   ├── cs_cz.py
│   └── en_us.py
├── .github/
│   ├── pull_request_template.md
│   └── workflows/
│       ├── tests.yml
│       └── record-triage.yml
├── conftest.py
├── pytest.ini
├── pyproject.toml
├── allurerc.mjs
├── package.json
├── package-lock.json
├── .nvmrc
├── .env.example
├── .gitignore
├── README.md
└── AGENTS.md
```

This is a target structure, not a list of files to create in advance. Folders and abstractions are introduced gradually according to the priorities in section 4.6 and only when they have a concrete first use.

**Two runtimes.** Tests, fixtures, and all scripts in `scripts/` are Python; the Python version is pinned in `pyproject.toml` (`requires-python`). Allure Report 3 is a Node.js tool, so the project also needs Node.js in an LTS version pinned in `.nvmrc`; Node.js is used exclusively to generate the dashboard (section 6.1). Running tests and creating the detailed HTML report (`pytest-html`) do not require Node.js. The README therefore lists both prerequisites: `pip install -e .` and `playwright install` for tests, plus `npm ci` for a local dashboard preview.

| Part | Responsibility |
| --- | --- |
| `tests/ui` | Readable customer-behaviour scenarios for catalogue, cart, guest checkout, and localisation. They contain business assertions, suite markers, and, where applicable, a manual test-case ID. |
| `tests/api` | Fast read-only checks of Webservice availability, permitted resources, schemas, and selected catalogue or reference data under R-API. |
| `tests/unit` | Unit tests of helper scripts, especially sanitization of Allure results, and validation of data files against `data/schemas/`. |
| `pages` and `pages/components` | Stable locators, actions on one page, and reusable UI parts. They do not contain a test scenario, test data, or business assertions. |
| `flows` | Composite actions spanning multiple pages, for example the checkout journey. Introduce them only when the same sequence is used in more than one test. |
| `fixtures` | Preparation of an isolated browser context, guest inputs, cart, and locale; cleanup concerns only browser state and cart. Fixtures for state-changing exceptions and artifacts enforce R-STATE and R-ART. pytest registers them through the root `conftest.py`; a test requests only what it needs. |
| `clients` | `prestashop_webservice_client.py` is the only layer for `/api/` under R-API. It contains neither business assertions nor the key. |
| `data` | Versioned, non-sensitive reference data and the recorded baseline of expected values (R-PRE-03). Every data file has a JSON Schema in `data/schemas/`. `catalog.json` holds the reference-data expectations of the API tests (category names, required active currencies, country). `maintenance-records.jsonl` is evidence for metrics; triage records are kept on the separate `evidence` branch (R-EVID-01). Data must not contain passwords, tokens, or personal data. |
| `factories` | Generation of non-conflicting local inputs, such as a guest address. They do not create or delete application data through API or UI. |
| `config`, `pytest.ini`, and `pyproject.toml` | Central environment selection, UI and API URLs, timeouts, markers, parallel-execution scope, and Python dependencies. `reporting_policy.py` is the single source of reporting rules (R-REP-01). |
| `scripts` | Sanitization, published-output check, reporting-policy export, metrics, submission recommendation, evidence recording, and the infrastructure-retry wrapper (R-RETRY-02). Details in sections 5.4, 6.1, 6.3, and 6.5. |
| `support` | Small technical utilities with no knowledge of a specific page, for example run-ID generation, writing `run-metadata.json`, or money comparisons. |
| `i18n` | Only expected critical text for localisation tests. Normal functional tests do not depend on exact text. |
| `.github/workflows/tests.yml` | All test suites, result aggregation, notifications, and `publish-dashboard`; it reads retention and notification values from the reporting policy (R-REP-01). |
| `.github/workflows/record-triage.yml` and `.github/pull_request_template.md` | Form for recording triage and checkpoint for recording maintenance under R-EVID. |
| `allurerc.mjs`, `package.json`, `package-lock.json`, and `.nvmrc` | Allure Report 3 configuration, pinned version of the `allure` npm package, and Node.js version (section 6.1). |
| `../.gitignore` | Entries from R-ART-07 and `node_modules/`. |
| `README.md` and `AGENTS.md` | Prerequisites (Python and Node.js), running tests and the dashboard, a link to the published dashboard and the Product Owner summary, and architectural rules. `AGENTS.md` references the rule IDs from the index. |

### 4.2 Concrete framework elements

**Page objects and components**

- `HomePage` opens the default URL for a selected locale and exposes search.
- `SearchResultsPage` works with search results; `ProductCard` represents one product card.
- `ProductDetailPage` opens a product, selects a variant, and adds it to the cart.
- `CartPage` and `CartItem` work with cart lines, quantity, and cart total.
- `CheckoutPage` operates address, shipping, available offline payment methods, mandatory consents, and order review before confirmation.

**Repeated flows**

`CheckoutFlow.prepare_order(customer, checkout_scenario)` performs the repeated journey from a prepared cart to order review before confirmation. Its parameters hold variable data such as customer type, country, currency, shipping, and offline payment; the flow must not decide whether the result is correct or confirm an order. Only a test under R-STATE-03 may confirm an order.

In the first tests, cart assertions remain directly in the test so that product, variant, quantity, and price are fully visible. `CartFlow.expect_contains(items)` is introduced only after the same composite assertion demonstrably occurs in at least two scenarios. Even then, the test calls it so the assertion remains explicit in the test body.

**Read-only API client**

`PrestaShopWebserviceClient` accepts `api_url` and the key from configuration and provides methods such as `get_api_root()`, `get_resource_schema(resource)`, and `list_resources(resource, filters, display, limit)`. It returns parsed XML or JSON responses but contains no assertions. When the client starts, it first reads `/api/`, and a test verifies which resources and operations the key actually permits. Currently confirmed GET resources are `products`, `combinations`, `stock_availables`, `categories`, `currencies`, `countries`, `carriers`, `manufacturers`, `product_options`, `product_option_values`, and `search`. `customers` is also exposed but excluded from the initial suite (R-API-04).

**R-API rules: read-only Webservice API and key**

- **R-API-01:** `PrestaShopWebserviceClient` is the only layer that communicates with `/api/`. It provides GET methods only; any attempt to use POST, PUT, PATCH, or DELETE fails locally before a request is sent.
- **R-API-02:** The key is passed only in the `Authorization` header (Basic Auth with an empty password), never in a URL, source code, client-method parameter, log, or report.
- **R-API-03:** A test uses only resources explicitly exposed for the key by the root `/api/` response. No resource is assumed merely from general documentation.
- **R-API-04:** The `customers` resource, addresses, and orders are not read without an explicit test purpose and approval because they may contain personal data. Queries do not use unrestricted `display=full` and limit responses through `display`, `filter`, and `limit` to the fields and records needed for the assertion.
- **R-API-05:** The API is not used to create, change, or clean up store state. The technical API `price` value is not compared with a UI price because it excludes tax and context-dependent rules; UI prices are verified against the recorded baseline (R-PRE-03).

**Fixtures**

| Fixture | Purpose |
| --- | --- |
| `locale` | Creates a clean browser context and explicitly selects `/en/` or `/cs/`; a test never inherits a locale from a prior run (R-PAR-01). |
| `product_in_stock` | Verifies through `products`, `combinations`, and `stock_availables` a known product and variant from the approved dataset. The stock relationship uses `id_product`, `id_product_attribute`, and `quantity`, and considers `depends_on_stock` and `out_of_stock`. For a product with combinations, it checks the row of the specific combination; the row with `id_product_attribute = 0` holds the product total and is used only for a product without combinations. If the prerequisite is not met, the test ends with a clearly labelled test-data failure (R-PRE-02). |
| `clean_cart` | Creates or clears an isolated cart before the test and performs only safe cart cleanup afterwards. |
| `guest_checkout` | Prepares a guest address and cart for checkout through order review before confirmation. It does not create an account or order. |
| `logged_in_customer` | Uses the dedicated account from secrets and creates Playwright `storage_state` from it; the account is not used concurrently (R-PAR-03). Because a signed-in customer's cart persists on the server between runs, it empties the cart through the UI before and after the test. |
| `registration_enabled` | Before registration is submitted, verifies the R-STATE-02 and R-STATE-04 conditions (`schedule` trigger, active `registration` marker, one worker, concurrency lock); otherwise stops the test. |
| `order_confirmation_enabled` | Before an order is confirmed, verifies the R-STATE-03 and R-STATE-04 conditions (`order_confirmation` job, `workflow_dispatch`, `confirm_order=true`, one worker, only the `order_confirmation` marker active); otherwise stops the test. The single-marker condition applies to this separate pytest run, not to the full logical `pre_submission` suite. |
| `sensitive_artifacts_disabled` and `non_sensitive_failure_artifacts` | Create a browser context without recording, or with recording for permitted markers, always before navigation (R-ART-01 and R-ART-03). |

**Test data**

- `products.json` contains only approved stable products: internal identifier, URL slug for navigation only (the slug may differ from the product name and is never used as an oracle), variant (combination `id_product_attribute`) if the product has one, otherwise `0`, expected displayed price per currency for that variant and any discounted price (baseline under R-PRE-03), and the minimum stock `min_stock`. The API-name language is explicit because `name` is multilingual.
- `checkout-scenarios.json` contains a small matrix of critical country, currency, shipping, offline-payment, and customer-type combinations, including the baseline of shipping and payment methods offered for each combination. Broader combinations are chosen with a risk-based/pairwise approach, not as a Cartesian product.
- Discount codes are not part of the initial dataset or test suite: current exploration has not confirmed a UI field for entering them. A product discount and its reduced-price display may instead be verified through a pre-approved product.
- `locale-expectations.json` or typed files in `i18n/` contain a small set of critical Czech and English text, currency formats, and error messages exclusively for localisation tests.
- Every data file has a JSON Schema in `data/schemas/`; `tests/unit/test_data_schemas.py` validates it in the test-code checks.

### 4.3 Data, configuration, and credentials

Reference data in `data/` is JSON because it is small, easy to version, and directly usable from Python. Each entry has an owner, purpose, and prerequisites; changing a price, variant, or stock state changes the dataset and must be visible in code review.

A UI test creates only the temporary state needed for its scenario: an isolated browser context, guest address, and cart. Persistent state (account, order) is created only by the R-STATE exceptions. Product, stock, and shipping are not created by bypassing the application without a confirmed data-management mechanism; approved test data is used instead.

#### R-PRE rules: execution prerequisites

The strategy does not prescribe specific IDs, accounts, prices, or discounts; those are selected for a given environment and can change without changing this design. Other document sections describe risks or design and do not establish additional confirmations.

- **R-PRE-01:** The table below is the single authoritative source of prerequisite status. Before a scenario is added to an automated suite, its prerequisites must be recorded in a dataset or operating documentation; a scenario joins a blocking suite only after they are confirmed.
- **R-PRE-02:** A missing prerequisite is not a reason to bypass the application or add a fragile test. An existing test fails clearly as a data or environment issue.
- **R-PRE-03 – test oracle:** Business rules for tax, exchange rates, rounding, discounts, shipping, and payment are not available, and the strategy does not wait for them. Expected values are a recorded baseline: the values observed in the UI when the dataset was approved (price per currency, discounted price, shipping and payment methods offered per checkout scenario), stored in `products.json` and `checkout-scenarios.json`. Tests also verify internal consistency that does not depend on unknown rules: line total = unit price × quantity, cart total = sum of lines (plus shipping in checkout), and the symbol and format of the selected currency. A deviation from the baseline is triaged under R-RETRY-04; if it is confirmed as intended, the baseline changes in a reviewed PR.

| Area | Status and requirement before suite inclusion |
| --- | --- |
| Smoke-test product | **Selected on 27 Nov 2026:** sweater (product 2, combination 9 = size S, discounted; stock 1194, Appendix A). Before every run it must be active, publicly visible, verifiable through the API, and have stock `quantity` of at least `min_stock` (the number of planned R-STATE-03 order confirmations plus a margin for purchases by other participants; initially 10). Record it in `products.json`. **Approved on 30 Nov 2026 for the API dataset:** the mug (product 6, without a combination, `id_product_attribute` 0), so the dataset contains one product with a discounted combination and one without (Appendix A); the same stock rules apply. The framed poster (product 4, combination 16 = 40x60 cm) remains a candidate and is not in `products.json`. |
| Read-only API | **Confirmed:** `/api/` is reachable over HTTPS, the key is GET-only, and it exposes catalogue, stock, and reference resources. Usage rules are defined in R-API. |
| Price and product discount | **Decided:** no business rules are available; the expected price in CZK, EUR, and USD and any product discount are recorded in the UI as a baseline under R-PRE-03. The project author owns the baseline. |
| Customer | **Created on 27 Nov 2026:** the dedicated account with one Czech address was created once through the UI; its credentials are stored only in secrets (`STANDARD_CUSTOMER_EMAIL`, `STANDARD_CUSTOMER_PASSWORD`). Registration (R-STATE-02) uses addresses at `example.com`, a domain reserved by RFC 2606 to which mail is never delivered. **Confirmed on 27 Nov 2026:** the store registered `test@example.com` without email confirmation. Because mail is never delivered, password recovery is impossible; if the dedicated account's password is lost, create a new account and update the secret. |
| Checkout | **Observed:** English guest checkout with a currency switch, Czech address, and offline payment reached order confirmation during manual exploration. On 27 Nov 2026, the shipping and payment methods were recorded for CZ (English UI with CZK for guest and registered customer; Czech UI with EUR and USD), US, FR, and UK (Appendix A); only the Czech address offers a payment method. Before a checkout scenario joins a suite, record the shipping and payment methods offered for its combination (R-PRE-03). Automated order confirmation is permitted only under R-STATE-03. |
| Environment | **Confirmed:** this is a shared test instance with target `/en/` and `/cs/` URLs. The team must know the responsible person, change-announcement channel, and process for an outage or data change. |

#### Configuration and secrets

`config/environments.py` contains public, non-sensitive settings for the single `training` environment (`base_url`, `api_url`); the `TEST_ENV` variable therefore accepts only `training`. `config/settings.py` contains the registration email domain `example.com` and address prefix (R-STATE-02). `config/reporting_policy.py` is the single source of reporting rules (R-REP-01). `config/settings.py` and `pytest.ini` contain timeouts, markers, and the global switch-off of recording artifacts (R-ART-01); retry is not part of the baseline configuration (R-RETRY-01). The framework uses the synchronous Playwright for Python interface and synchronous pytest tests; it does not use `asyncio` or `await`.

| Stored in the versioned repository | Stored in local `.env` and CI/CD secrets |
| --- | --- |
| environment name `training`, `base_url`, `api_url`, non-sensitive timeouts, suite markers, stable-product identifiers, expected business values, and variable names | read-only API key, dedicated test-account credentials, any CI token, and optional notification webhook URLs |

`.env.example` contains only the required variable names, such as `TEST_ENV`, `STANDARD_CUSTOMER_EMAIL`, `STANDARD_CUSTOMER_PASSWORD`, and `PRESTASHOP_READ_API_KEY`, never their real values. A missing mandatory variable stops the run with a clear error naming the variable rather than an unclear sign-in or API failure. The check is lazy: `TEST_ENV` is required when the session `settings` fixture is first used, and each secret only when a fixture that needs it is first used (`pytest.exit`). Unit tests and `pytest --collect-only` therefore need no variables (5.1), and each CI job receives only the secrets its suite needs.

### 4.4 Basic team rules

| Area | Code-reviewable rule |
| --- | --- |
| Naming | Test files use `test_<area>.py`, page objects use `<area>_page.py`, components use `<name>_component.py`, and flows use `<name>_flow.py`. A test function is named `test_<behaviour>`, for example `test_guest_customer_can_review_checkout_with_bank_transfer`; it is not a technical detail or sequence number. |
| Markers and test management | Every test has one area marker (`catalog`, `cart`, `checkout`, `login`, `registration`, `account`, `order_confirmation`, `localization`, `api`) and one priority marker (`p1` critical, `p2` high, matching chapter 3). Tests outside the R-STATE exceptions also have one suite marker, `smoke` or `regression`; a quarantined test additionally has `quarantine` (R-RETRY-05). All markers are registered in `pytest.ini` and enforced with `--strict-markers`. Suites select tests only through the expressions in the table below; suite keys in the reporting policy are `pr_smoke`, `nightly`, `quarantine`, `diagnostic`, `scheduled_registration`, and `pre_submission`. If the team uses Xray, Zephyr, or another test-management tool, add a manual test-case ID, such as `[TC-1245]`; do not invent IDs without such a tool. |
| Selectors | The target preference is `data-testid` or another stable attribute agreed with developers. Until it can be added to the training instance, use the most stable available attributes, verified on both Czech and English URLs. Do not use long CSS paths, `nth-child`, position-dependent XPath, or localised text in a normal functional test. |
| Repeated flows | Add a flow or shared assertion only on its second real use, when a change would otherwise require edits in multiple places. A one-off step stays in the test or page object. |
| Page objects | They contain locators, actions, and synchronisation with real page state. They do not contain `expect`, test data, fixed waits, or an entire business scenario across multiple pages. |
| API client | Follows R-API. |
| Flaky tests | Follow R-RETRY. |
| Ownership | The project author or designated test owner is responsible for every test. Reports must make it possible to find who analyses a failure and by when they decide its cause (R-EVID-01). |
| Sensitive data | Follow R-ART. Assess whether every new value is secret before adding it. |

| Suite (policy key) | pytest selection |
| --- | --- |
| `pr_smoke` | `-m "smoke and not quarantine"` |
| `nightly` | `-m "(smoke or regression) and not quarantine"` |
| `quarantine` | `-m quarantine` |
| `diagnostic` | The marker expression from the run input, always combined with `and not registration and not order_confirmation` |
| `scheduled_registration` | `-m registration` |
| `pre_submission` | Job `critical`: `-m "p1 and not quarantine and not order_confirmation"` plus changed scenarios (6.5); job `order_confirmation`: `-m order_confirmation` |

### 4.5 Test-design rules

The following rules are binding for future AI agents as well and serve as a review checklist.

1. **One test verifies one named behaviour and expected result.** For example, changing quantity recalculates the cart price. The deliberate exception is a labelled non-blocking end-to-end checkout journey: it verifies a defined customer journey from prepared cart to order review before confirmation, not unrelated account or localisation behaviour. It runs in `nightly` and `pre_submission`, never in the blocking `pr_smoke`.
2. **Tests follow Arrange–Act–Assert.** Fixtures or factories prepare data, page objects or flows perform actions, and business assertions are visible in the test. A page object exposes properties or methods returning Playwright `Locator` objects for values the test verifies; it may wait for page load but does not decide whether behaviour is correct.
3. **Assertions verify content and business meaning, not only existence.** A cart test verifies the selected product identifier/name, variant, quantity, line price, and total; a visible cart is not sufficient. An API test verifies a successful response, the required schema, and a concrete value from a selected resource, such as the stock or active state of an approved product. It must not compare a whole response body or unstable values such as generated IDs, timestamps, or collection ordering that is not guaranteed.
4. **Every test is repeatable in isolation, and parallel execution has explicit conditions** under R-PAR.
5. **The read-only API verifies prerequisites and available data; UI verifies customer behaviour.** API tests cover only resources under R-API-03: for example product existence and active state, variant, stock availability, currency, country, and API schema. UI verifies product search, variant selection, cart contents, displayed price, form validation, and shipping and payment availability up to order review. The API does not replace UI tests for cart price or payment availability when it does not provide the same business context. Database state and internal administration are not asserted without approved access.
6. **Functional and localisation checks do not mix.** A functional test begins with an explicit localised URL and uses stable selectors. A Czech-translation, currency-format, or error-message check is a separately labelled localisation test and compares only predefined critical text.
7. **A test must not hide failure.** It must not contain an unjustified `pytest.mark.skip`, an empty or overly broad `except`, a conditional skipped assertion, or an ignored action failure. In review, change at least one expected value intentionally and verify that the test fails.

### 4.6 Initial framework increments by priority

| Order | Increment | Covered risk |
| --- | --- | --- |
| 1 | `PrestaShopWebserviceClient`, `test_webservice_access.py`, and safe retrieval of `/api/` | **Confirmed through exploration:** API availability, read-only permissions, and actual resources (R-API). For the first checks, choose only catalogue and reference data without personal information. |
| 2 | `test_products_api.py`, `test_catalog_api.py`, and an API data fixture based on actual permissions | Fast verification of an approved product, multilingual name, variant, stock (`id_product`, `id_product_attribute`, `quantity`), and reference data without changing store state. |
| 3 | `HomePage`, `SearchResultsPage`, `ProductDetailPage`, `CartPage`, the `product_in_stock` fixture, and `test_cart.py` | Stable English smoke journey: **open catalogue → find known product → open detail → choose variant → add to cart → verify product, quantity, and price in cart**. Product, variant, and stock prerequisites are verified through the API before the run. |
| 4 | `CheckoutPage`, the `guest_checkout` fixture, `CheckoutFlow`, and one non-blocking checkout scenario | **English locale → currency switch → guest → Czech address → available offline payment method → mandatory consents → order review before confirmation.** The separate `test_order_confirmation.py` (**dedicated account → stable product that is not the final item in stock → offline payment → confirmation**) is added only after the R-STATE-03 and R-STATE-04 safeguards are implemented. |
| 5 | The `locale` fixture, `i18n/`, `test_localization_currency.py`, a data matrix for representative combinations, and a separate search and image-loading scenario | Correct Czech/English locale and currency display without dependence on prior browser state; protection of currently working image display. |
| 6 | Extend `CheckoutPage`, `guest_checkout`, and address data with negative scenarios | Mandatory consents, country/state/postcode dependencies, and guest-address validation without creating an account or order (guest records are accepted under R-STATE-01). |
| 7 | `RegistrationPage`, `LoginPage`, `customer_factory.py`, `test_registration.py`, `registration_enabled`, and a separate CI job | Registration, sign-in, birth date, and mandatory consents under R-STATE-02. |

**Minimum deliverable (MVP):** increments 1–4 together with the test-code checks, `pr_smoke`, `nightly`, and `publish-dashboard` workflows. Increments 5–7 and the diagnostic suite follow as time allows; trace upload is not planned while the repository is public (R-ART-04); until they exist, the corresponding chapter 3 risks are reported as not covered by automation.

### 4.7 Technical baseline and Definition of Done

| Area | Decision |
| --- | --- |
| Browser and viewport | Chromium in all suites; Firefox and WebKit only in the diagnostic suite. Desktop viewport 1280×720; mobile devices are out of scope. |
| Runtime and dependencies | Python 3.14, the same version locally and in CI (`requires-python = ">=3.14"` in `pyproject.toml`; CI reads it through `actions/setup-python`). Runtime: `pytest`, `pytest-playwright` (custom fixtures build on its `browser`, `context`, and `page` fixtures), `pytest-xdist` (API tests only), `pytest-timeout`, `pytest-html`, `allure-pytest`, `httpx`, `jsonschema`, and `python-dotenv` (loads the local `.env`; real environment variables take precedence, CI uses secrets only and has no `.env`). Development: `ruff`, `mypy`, and `pip-audit`. Dependencies and their version ranges are declared in `pyproject.toml`; the project has no `requirements.txt`. |
| Timeouts | Playwright `expect` 10 s, navigation 30 s; single test 120 s (`pytest-timeout`). Job timeouts: test-code checks 10 min, `pr_smoke` 15 min, `nightly` 45 min, `pre_submission` 30 min, `scheduled_registration` 15 min. |
| Repository and GitHub plan | By agreement with the instructor, the repository is public on a free GitHub account. GitHub Pages from a private repository would require a paid plan. Logs, job summaries, and artifacts of a public repository are readable by anyone, so their content is governed by R-ART-09. GitHub disables scheduled workflows of a public repository after 60 days without repository activity. |
| Branch protection | A ruleset on `main`: changes only through a PR, required checks `test-code-checks` and `pr_smoke`, no force push. Required approvals: 0, because the project has a single author (self-review against the 4.4 and 4.5 checklists). The ruleset is enabled only after the `nightly` suite has passed 5 consecutive runs; until then `pr_smoke` runs on every PR but blocks nothing, so the initial `smoke` tests meet the Definition of Done below before the suite becomes blocking. |
| Forks | A PR from a fork receives no secrets, so `pr_smoke` runs only for PRs from branches of this repository. Workflows never use `pull_request_target`. |
| Workflow permissions | Default `permissions: contents: read`. Only `publish-dashboard` and `record-triage` have `contents: write`; `publish-dashboard` uses `concurrency: gh-pages`. |
| Load on the shared instance | At most 4 parallel API requests per run. UI tests run serially by default and in parallel only under the R-PAR-02 conditions. Load and performance tests are not run. |
| Definition of Done for a test | It passes the 4.4 and 4.5 checklists; it fails when an expected value is deliberately broken; it passes 5 consecutive nightly runs before joining a blocking suite; the README is updated if the test changes how the project is run. |

## 5. CI/CD strategy for automated tests

Only an **independent test repository** containing Python, pytest, and Playwright is available. The e-shop source code, repository, and deployment pipeline are unknown, so this strategy cannot require application status checks, merge blocking, or deployment promotion gates. The test pipeline validates changes to the test code and regularly or manually checks the publicly accessible training store.

The instance will not change or be reset during the course, but it is shared with other participants. Automation therefore never deliberately changes products, prices, or stock settings and, apart from the guest records accepted under R-STATE-01, creates persistent state only through the two controlled R-STATE exceptions.

### 5.1 Test suites and failure decisions

| Test suite | Contents | Trigger | Pipeline and blocking | Result owner |
| --- | --- | --- | --- | --- |
| Test-code checks | Python formatting and linting, type checking, dependency security check, `pytest --collect-only`, and fast unit tests of helper scripts. No URL or credentials are required. | Every pull request and merge to the default branch of the test repository. | Test-repository CI; **blocks a test-code merge**. | PR author and reviewer; the author of the change fixes a failure. |
| Fast API and UI smoke (`pr_smoke`) | UI and `/api/` availability, schema of permitted read-only resources, verification of an approved product/variant/stock, and search – product detail – cart flow. | Every test-repository pull request and manual execution. | Independent test pipeline; **blocks a test-code merge**, never the store. | PR author and test owner. |
| Nightly regression (`nightly`) | Broader risk-based/pairwise coverage of catalogue, variants, localisation, currencies, sign-in using a dedicated account, guest address, payments through order review, images, and negative scenarios; broader read-only API queries. | `cron: '0 1 * * *'` (01:00 UTC) against the shared instance. | Independent test pipeline; does not block a previously merged change. A confirmed problem is recorded for the final project. | Test owner on the next working day. |
| Quarantine (`quarantine`) | Tests moved to quarantine under R-RETRY-05. | Nightly after `nightly`, as a separate job. | Independent test pipeline; **blocks nothing**; results are visible separately. | Owner of the quarantined test. |
| Scheduled registration validation (`scheduled_registration`) | One `registration` scenario: unique email at `example.com`, valid birth date, mandatory consents, successful registration, and sign-in to the new account. | Weekly `cron` under R-STATE-02. | Independent test pipeline; **blocks nothing**. | Test owner on the next working day. |
| Pre-submission check (`pre_submission`) | Critical tests (`p1`), scenarios changed since the last successful `pre_submission` run (6.5), and one `order_confirmation` test through offline-order confirmation. | Manual `workflow_dispatch` only, under R-STATE-03. | Independent test pipeline; **blocks only the decision to submit the test project** (6.5). | Project author. |
| On-demand diagnostic suite | Marked scenarios for a browser, locale, or extended data matrix. It never contains `registration` or `order_confirmation` (4.4). | Manual parameterised pipeline run; the user enters a marker expression. | Independent test pipeline; **blocks nothing**. | Requester and test owner. |

Every run tests a versioned test-repository SHA. Because the store will not change during the course and its repository and build artefact are unavailable, the pipeline must not claim a link to an application commit, pull request, or deployment.

**Roles:** this is a solo project, so the project author is the test owner, result owner, and area owner in all tables. The reviewer is the instructor or a colleague when available; otherwise the author performs a self-review against the 4.4 and 4.5 checklists. The instructor acts as Product Owner for the submission decision (6.5).

#### R-STATE rules: controlled state-changing exceptions

- **R-STATE-01:** Regular suites (`pr_smoke`, `nightly`, diagnostic) never create an account or order. No suite deliberately changes a product, price, or stock setting. Accepted side effects are a stock decrease of one unit per R-STATE-03 order, covered by `min_stock` (4.3), and the guest customer record and guest address that PrestaShop stores when a guest checkout submits personal information and an address. A guest record has no password and cannot sign in, so it is not an account; its data are fictitious, generated by `address_factory.py` with a unique `ps-guest-<UTC date>-<run_id>-<n>@example.com` email, and are not cleaned up. Tests keep the number of guest checkouts to the listed scenarios. Apart from these side effects, only the two exceptions below may create persistent state.
- **R-STATE-02 – registration:** The single `registration` test runs only in the `scheduled_registration` job, started exclusively by a weekly `schedule` (`cron: '0 6 * * 1'`, Monday 06:00 UTC). The project author disables the schedule after the project is submitted. It uses a unique email `ps-reg-<UTC date>-<run_id>@example.com` (RFC 2606 domain; mail is never delivered). Success is verified through UI confirmation and sign-in to the new account, never through the `customers` endpoint.
- **R-STATE-03 – order confirmation:** The single `order_confirmation` test runs only in the `order_confirmation` job of the `pre_submission` suite, started exclusively by `workflow_dispatch` with explicit input `confirm_order=true`. It uses the project's own dedicated account, an approved product that is not the final item in stock, and an offline payment method. It calls `CheckoutPage.confirm_order()` only after a visible order-review assertion.
- **R-STATE-04 – exception isolation:** Both jobs have one worker. The registration job has its own `concurrency` group `prestashop-registration`; the order-confirmation job shares the `prestashop-dedicated-account` group with every job that signs in with the dedicated account (R-PAR-03). No PR, nightly, or other scheduled run, fork, or manual parameter may start them (except `confirm_order` for the order). They do not block other suites. The `registration_enabled` and `order_confirmation_enabled` fixtures enforce these conditions before the form is submitted.
- **R-STATE-05 – uncertain state:** After the form is submitted, the test is never automatically retried. A failure means `uncertain account state` or `uncertain order state`; the test owner (registration) or project author (order) verifies the state manually. The CI summary contains only the `run_id` and a safe statement that an account or order may have been created.
- **R-STATE-06 – artifacts:** Both scenarios retain only a safe text summary (R-ART-02).

### 5.2 Test location, pipeline, and run configuration

| Area | Location and execution | Why |
| --- | --- | --- |
| UI E2E, read-only API, smoke, nightly regression, scheduled registration, and pre-submission tests | Independent test repository; run after a PR, schedule, or manual invocation according to suite type. | Only test code, API documentation, the key, and the store URL are available. |
| Application tests and deployment pipeline | Outside the implementation scope; recommended to the development team (5.3). | The application repository, source code, and CI/CD are unavailable, so this project cannot enforce or verify the recommendation. |
| Current shared instance | Smoke, nightly, scheduled, and manual runs; regular scenarios are read-only or clear only their own browser context/cart. | No reset happens during the course and other participants' data must remain untouched (R-STATE-01). |

Environment selection is an explicit `TEST_ENV` input with a single allowed value, `training`; the pipeline resolves it to the predefined store URL. Manual runs do not accept arbitrary URLs, preventing accidental execution against another system.

Credentials never appear in parameters, datasets, or logs. In this scope, they are the read-only API key and the project's own dedicated test-account credentials, stored as GitHub repository secrets (`PRESTASHOP_READ_API_KEY`, `STANDARD_CUSTOMER_EMAIL`, `STANDARD_CUSTOMER_PASSWORD`); the CI token is the automatic `GITHUB_TOKEN` with the permissions under 4.7. The pipeline passes only required environment variables to tests; secret masking must be enabled and the framework never prints them. An environment with required reviewers or a branch restriction is not used, because `pr_smoke` runs on PR branches and scheduled runs must not wait for approval; GitHub does not pass repository secrets to workflows triggered from forks. OIDC and an external secret manager are not used, because neither the API key nor the e-shop account supports federated identity.

**Dedicated-account password rotation:** before changing the password, the test owner pauses nightly and manual runs that use the account, changes the password in the store, immediately replaces the corresponding `STANDARD_CUSTOMER_PASSWORD` CI secret, and starts a manual sign-in smoke check. Runs resume only after this check succeeds. The password never appears in a ticket, comment, report, or log; the old and new passwords are never used in one run.

### 5.3 Recommendation to the development team for application and deployment

Although the application repository and deployment pipeline are outside the available scope, the development team should add an independent post-deployment smoke gate in a test environment it manages. After a deployment, it should verify application availability, catalogue loading, and one safe customer journey without order confirmation. The gate should prevent promotion to the next environment when it fails, but it must not use or block the training-store e-commerce instance. It runs against the deployment created by that pipeline, uses only managed test data, and records the application SHA, deployment identifier, and target environment in its metadata.

The development team should also run unit and integration tests before deployment and publish a stable testability contract: a health endpoint, change notifications, and, where possible, `data-testid` selectors. Before adopting this recommendation, agree the gate owner, target environments, test data, timeout, rollback/promotion rule, and secret handling. These are recommendations, not confirmed properties of the current training instance.

### 5.4 Flaky-test rule

#### R-RETRY rules: retry and flaky tests

- **R-RETRY-01 – no masking:** There is no test-level retry (`pytest-rerunfailures` is not used); the only automatic retry is the infrastructure retry under R-RETRY-02. A retry is not a substitute for analysis. `wait_for_timeout`, fixed time delays, random repetition, and ignored failures are prohibited.
- **R-RETRY-02 – what may be retried:** Before retrying, the pipeline writes a sanitized retry classification to `run-metadata.json`: source job, HTTP/DNS/TLS signal, UI and `/api/` preflight results, and runner availability. It classifies a failure as retry-eligible infrastructure failure only for an unavailable or terminated runner with no test result; a DNS/TLS/connection failure; or a `502`, `503`, or `504` from the UI or `/api/` confirmed by the same preflight probe. Matching error-message text alone is insufficient. Assertion failures, timeouts while waiting for an expected application state, HTTP `4xx` responses, and test-code errors are never retried automatically and remain red. State-changing scenarios are never retried after form submission (R-STATE-05). Mechanism: `scripts/run_pytest_with_infra_retry.py` repeats the whole pytest invocation at most once and only for a retry-eligible classification; it is never used in the R-STATE jobs. If the runner itself is lost, the result owner starts "Re-run failed jobs" manually and records the event under R-EVID-01.
- **R-RETRY-03 – visible retry:** A successful infrastructure retry marks the PR check successful, but with a visible metadata warning: the test, failure type, first attempt, and retry must be traceable. Every such event counts towards the flaky-test rules; a recurring retry is not treated as an unremarkable success.
- **R-RETRY-04 – first analysis:** The result owner under 6.2 analyses the first failure; if it is likely a product defect, they hand it to the owner of the relevant product area. They decide whether it is an `application`, `test`, `data`, `environment`, or `infrastructure` issue and record it under R-EVID-01.
- **R-RETRY-05 – quarantine:** If the same test is confirmed as a false failure twice in 14 days or three times in the last 20 runs, its owner creates a fix within one working day and moves the test to a quarantine suite. Quarantine is a visible separate job, not a silent `skip` or `xfail`; the test is removed from blocking suites but continues to run and report.
- **R-RETRY-06 – return from quarantine:** A test returns after a reviewed fix and ten successful executions across at least five separate pipeline runs on the relevant environment. If the cause depends on data or environment, its return also requires confirmation that the cause was fixed.
- **R-RETRY-07 – move or delete:** Move a test down to a lower level when UI only works around a business rule verifiable by a unit/API test; move it to nightly or diagnostic coverage when its value does not justify PR frequency; delete it only with approval from the area owner when it no longer covers a valid requirement. Every such decision leaves a traceable link to its ticket and test change and is recorded under R-EVID-02.

Three failures of the same nightly test followed by a morning success do not alone prove a race condition. Before quarantining it, the owner compares run time, `run-metadata.json`, UI/API availability, test data, safe summary, and any permitted non-sensitive artifact or sanitized network log. Only a confirmed false failure meets the quarantine threshold; the fix may be an explicit wait for real application state, data isolation, a scenario move, or a frequency change — never a fixed time delay.

### 5.5 Performance, isolation, and parallelism

The pipeline separates independent work into jobs: static checks, helper unit tests, read-only API tests (parallel through `pytest-xdist`), and UI tests (serial, one worker).

#### R-PAR rules: isolation, parallel execution, and time limits

- **R-PAR-01 – isolation:** Every test is repeatable in isolation. It has its own browser context and unique `run_id` and does not depend on test order, cookies, account, cart, or order from a previous run. It never inherits language from a prior run or browser settings: it opens `/en/` or `/cs/` explicitly. English is the default smoke-suite language; Czech is verified separately.
- **R-PAR-02 – parallel execution:** The default mode for UI tests on the shared instance is serial; UI smoke starts with one worker. Read-only API tests may run in parallel (initial worker count `min(runner vCPU count, 4)`, tuned using actual duration and failure rate), as may UI tests that demonstrably do not change shared state, do not use the same account or cart, and use a non-conflicting product. Guest checkout through order review remains serial; state-changing exceptions have one worker (R-STATE-04).
- **R-PAR-03 – dedicated account:** The dedicated account is never used concurrently by two runs. Every job that signs in with it belongs to the `concurrency` group `prestashop-dedicated-account` with `cancel-in-progress: false`. GitHub keeps only one pending job per group, so a newer pending job replaces an older one; the replaced run is visible as cancelled. The `logged_in_customer` fixture also empties the persistent server-side cart (4.2).
- **R-PAR-04 – shared data:** A test must not assume the last stock item. Before parallel execution, only approved-product prerequisites are verified through the read-only API; the pipeline never seeds data or changes stock, prices, or shared products.
- **R-PAR-05 – time limits:** The overall suite timeout, individual test timeout, and worker limit are versioned configuration values (4.7); when exceeded, the job ends with a clear timeout rather than an indefinite wait. PR checks have a 10-minute budget and a hard 15-minute CI timeout; a run exceeding that limit is red. No additional UI scenario joins PR checks until PR-smoke p95 returns below 10 minutes.

Monitor runner queue time, runner acquisition time, CPU, memory, disk, browser usage, individual-job duration, retry rate, and failures by environment. If PR-smoke p95 duration exceeds its target, first move broad combinations to nightly coverage or API level before adding infrastructure. A 40-minute run is a performance incident: its owner splits jobs using measured duration and moves broad UI combinations to nightly or diagnostic coverage.

### 5.6 Failure reporting and artefacts

After failure, the test-repository PR or scheduled/manual run links to one test run. Its summary distinguishes an `application` (store defect), `test`, `data`, `environment`, and `infrastructure` issue; until verified, it is labelled `awaiting_analysis`, not an application defect.

| Artefact | Content and restriction | Location |
| --- | --- | --- |
| Test result and error | Test name, step, assertion, stack trace, marker, attempt, and cause classification. No credentials or personal data (R-ART-06). | Job summary and the JUnit and HTML report (`pytest-html`) of the test pipeline; linked from the test-repository PR or run detail. |
| Screenshot, trace, video, browser and sanitized network log | Only for permitted non-sensitive scenarios under R-ART-03 to R-ART-05. | Artifact of the relevant UI job (public under R-ART-09), linked from the failed test report; attached to the analysis ticket when needed. |
| Safe text summary | For sensitive scenarios instead of recording artifacts (R-ART-02). | Job summary and report. |
| Run metadata | See the table below. | `run-metadata.json`, job summary, and report. |
| Environment information | UI/API availability, non-sensitive response, and dataset used. | Test-run attachment; helps distinguish a store problem from an environment outage. |

Every run creates, through `support/run_metadata.py`, a small secret-free `run-metadata.json` and shows the same data in its pipeline summary:

| Data | Source |
| --- | --- |
| Start/end time, duration, and run URL | CI platform |
| Suite type, markers, worker count, browser version, and outcome | pytest parameters and result |
| Environment label, technical `environment_id` `training`, and sanitized base URL | `config/environments.py`, selected by `TEST_ENV=training` (contains no secret) |
| Test-code SHA and ref | Test-repository checkout |
| Retry classification | Preflight check under R-RETRY-02 |

The metadata accompanies every JUnit and HTML report and identifies the exact test revision, environment, and pipeline run. Application SHA and deployment identifier are not reported because they are unavailable. Retention, the central dashboard, and long-term trends are defined in chapter 6; regardless of where the report is later stored, the pipeline-run link, environment, and test SHA must remain available.

## 6. Reporting strategy and automation-value management

This chapter separates two purposes. A **detailed run report** answers “why did this test fail?” and remains in CI artifacts whose content is limited by R-ART. The **Allure Report 3 dashboard** answers “is the suite healthy over time?” and shows only sanitized, aggregated data and history. Grafana and a test-management tool are intentionally not introduced: for an independent training test repository, they would require an additional server, data source, and access administration without improving analysis of an individual failure.

### 6.1 Tools, data source, and implementation rules

The Python adapter `allure-pytest` runs tests through `python -m pytest --alluredir=allure-results` and creates raw results in `allure-results/` alongside always-retained JUnit XML and `run-metadata.json`. Each test job uploads an internal CI artifact named `raw-allure-results-<job-id>` from its own directory; an aggregation job downloads them to `raw-allure-results/<job-id>/`, sanitizes every job's results separately, and only then merges sanitized results.

The **Allure Report 3 CLI** is a separate Node.js report/dashboard generator (npm package `allure`). Its version is pinned in `package.json` and `package-lock.json`, the Node.js version in `.nvmrc`, and the report configuration (name, `historyPath`, output directory) in `allurerc.mjs` in the repository root. Besides Python for the sanitization scripts, the `publish-dashboard` job therefore also sets up Node.js: `actions/setup-node` with `node-version-file: .nvmrc` and `cache: npm`, then `npm ci` and `npx allure generate` over the sanitized input. Test jobs do not need Node.js. The README describes the local dashboard preview (`npm ci`, `npx allure generate`, `npx allure open`).

The pipeline creates two distinct outputs:

1. **Detailed CI artifacts:** JUnit XML, `run-metadata.json`, HTML report (`pytest-html`), and permitted Playwright artifacts on failure (R-ART). In a public repository, anyone can download them, so their content is limited by R-ART-09.
2. **Dashboard input:** `scripts/sanitize_allure_results.py` creates new `allure-dashboard-results/` from allowlisted fields only. It never publishes or copies the original `allure-results/`, attachments, or their files. The Allure Report 3 CLI generates the dashboard only from this directory.

The sanitization script uses a fail-closed allowlist: test name, stable test ID, suite name, risk area, browser, the non-personal environment label `training`, status, duration, retry count, test SHA, run time, `pipeline_started_at`, `pipeline_finished_at`, `pipeline_duration`, trigger type, failure classification, and CI-run link. It excludes an unknown or unallowlisted field; from permitted text fields it removes query strings and replaces known secret values with `[REDACTED]`. `tests/unit/test_sanitize_allure_results.py` contains positive and negative samples for an email, address, password, token, cookie, and URL with a query string, plus a sample that preserves a non-personal stable test ID and risk area. Before publication, `scripts/check_published_report.py` searches the resulting output for CI-secret values and patterns such as `Authorization`, `Bearer`, `password`, `cookie`, `set-cookie`, `token`, and `storage_state`; this scan is a second layer of protection, not a substitute for the allowlist.

Before generation, the `publish-dashboard` job checks out the `gh-pages` branch and retrieves only its previous `dashboard-history/`, sets `historyPath` in `allurerc.mjs`, generates the report, runs `scripts/prune_allure_history.py` with the retention from the reporting policy, and atomically publishes the new sanitized dashboard and history back to `gh-pages` (`permissions: contents: write`, `concurrency: gh-pages`). GitHub Pages serves the `gh-pages` branch; on a free account this requires a public repository (4.7). This lets the dashboard show at least five automatically collected pipeline runs without manually uploading data. In the rest of this document, “Allure dashboard” means this published Allure Report 3 dashboard, not a separate product.

#### R-REP rules: reporting policy and publication

- **R-REP-01 – single source:** `config/reporting_policy.py` is the single source of reporting rules. For every suite it contains its key, JUnit/metadata and detailed-artifact retention, permitted Playwright artifact types, history retention, notification mode (`never`, `on_failure`, `always`), and target channels. `scripts/export_reporting_policy.py --suite <suite>` writes values to `GITHUB_OUTPUT`; `.github/workflows/tests.yml` defines only triggers and jobs and must not contain duplicated retention (`retention-days` reads the output) or notification decisions. Concrete values per suite are defined in the table in 6.2.
- **R-REP-02 – publication:** Only allowlisted output that passed `check_published_report.py` is published to `gh-pages`: the sanitized dashboard, `dashboard-history/`, `metrics.html`, `dashboard-metrics.json`, and `pre-submission/` summaries (6.5). The branch never contains raw results, CI artifacts, or attachments. A finding during the check fails the publish job.
- **R-REP-03 – history:** Allure Report 3 stores history separately by suite in `dashboard-history/<suite>/history.jsonl`; `pr_smoke` never mixes with `nightly`, `quarantine`, `scheduled_registration`, or `pre_submission`. The diagnostic suite creates no dashboard record.
- **R-REP-04 – notification content:** A notification contains only the suite name, outcome, count of new/repeated failures, a link to the CI run (for the Product Owner, only to the public summary), and the recommended next step. It never contains account names, parameterized URLs, error messages, screenshots, or attachments.
- **R-REP-05 – channels:** The `project-private-test-alerts` target serves the team; the `eshop-stakeholders` target is used only for the `pre_submission` summary for the Product Owner. Webhooks `TEAMS_WEBHOOK_URL` or `SLACK_WEBHOOK_URL` and `STAKEHOLDER_WEBHOOK_URL` are optional secrets; when a webhook is absent, the workflow creates the same safe CI summary without attempting to send it.

| Rule | Where configured |
| --- | --- |
| Raw Allure results, JUnit XML, and job merge | `allure-pytest` dependency in `pyproject.toml`; pytest options in `pytest.ini`; `Run tests`, `Upload raw results`, `Download raw results`, and `Aggregate dashboard input` steps in `.github/workflows/tests.yml` |
| Stable run metadata | `support/run_metadata.py`; `Write run metadata` step in `.github/workflows/tests.yml` |
| Detailed HTML report | `pytest-html` dependency; `--html` option in `pytest.ini`; uploaded as a CI artifact |
| Recording artifacts and trace | under R-ART: `config/settings.py`, `pytest.ini`, fixtures in `conftest.py` |
| Sanitized dashboard input and pre-publication check | `scripts/sanitize_allure_results.py`, `scripts/check_published_report.py`, sanitization unit tests; `publish-dashboard` job |
| Triage and maintenance metrics | `scripts/build_dashboard_metrics.py` (R-EVID-04); `publish-dashboard` job |
| Allure Report 3 CLI and Node.js | `package.json`, `package-lock.json`, `.nvmrc`, `allurerc.mjs`; `actions/setup-node`, `npm ci`, and `npx allure generate` steps in the `publish-dashboard` job |
| Suite-separated history and its retention | `allurerc.mjs`, `scripts/prune_allure_history.py`, `config/reporting_policy.py`; `gh-pages` branch |
| Detailed-artifact upload and retention | `config/reporting_policy.py`; `scripts/export_reporting_policy.py`; `actions/upload-artifact` step using a `GITHUB_OUTPUT` value |
| Teams/Slack notification | `config/reporting_policy.py` (mode and target); optional webhook secrets; `notify` job in `.github/workflows/tests.yml` |
| Submission recommendation and Product Owner summary | `scripts/evaluate_pre_submission.py`; `Evaluate pre-submission` step in the `pre_submission` job |

### 6.2 Reporting by run type

This table specifies the content of `config/reporting_policy.py` for all suites (R-REP-01).

| Run type (policy key) | Report / dashboard | Artifacts | Access | Retention | Notification | Initial triage |
| --- | --- | --- | --- | --- | --- | --- |
| PR smoke and fast API (`pr_smoke`) | CI job summary, detailed HTML report (`pytest-html`) as a CI artifact, and a sanitized Allure-dashboard record | JUnit XML and `run-metadata.json` always; on failure only artifacts under R-ART-03 and R-ART-04 | Public (R-ART-09) | Metadata/JUnit 30 days, detailed artifacts 7 days, dashboard history 180 days | `never`: no Teams/Slack message; a red status check and PR link | PR author during working hours |
| Nightly regression (`nightly`) | Detailed HTML report (`pytest-html`) in CI and sanitized Allure dashboard with history and trend | JUnit XML and metadata always; on failure artifacts under R-ART-03 and R-ART-04 | Public (R-ART-09) | Metadata/JUnit 90 days, detailed artifacts 14 days, dashboard history 180 days | `on_failure`: one message to `project-private-test-alerts` only for a new or repeated failure; never for success | Test owner on the next working day; flaky is an additional status, not a cause |
| Quarantine (`quarantine`) | Separate CI summary, detailed HTML report, and a separate sanitized dashboard record | As `nightly` | Public (R-ART-09) | As `nightly` | `never` | Owner of the quarantined test in the weekly quarantine review |
| Diagnostic suite (`diagnostic`) | CI summary and detailed HTML report; no dashboard record | JUnit XML and metadata always; on failure artifacts under R-ART-03 and R-ART-04 | Public (R-ART-09) | Metadata/JUnit 30 days, detailed artifacts 7 days | `never` | Requester |
| Pre-submission check (`pre_submission`) | CI summary with submission recommendation, detailed HTML report (`pytest-html`), sanitized dashboard record, and a public summary for the Product Owner (6.5) | JUnit XML and metadata always; in the `critical` job on failure artifacts under R-ART-03 and R-ART-04 (as `nightly`); for `order_confirmation` only a safe text summary (R-ART-02) | Public (R-ART-09); the Product Owner uses the public summary | Metadata/JUnit 180 days, detailed artifacts 30 days, dashboard history and summaries 180 days | `always`: one message to the author in `project-private-test-alerts` and one to `eshop-stakeholders` with a link to the public summary; no broadcast | Project author immediately; after order submission R-STATE-05 applies |

First-triage categories are the same for all suites: `application`, `test`, `data`, `environment`, `infrastructure`, or `awaiting_analysis`. Triggers (`pull_request`, `cron: '0 1 * * *'` for `nightly` and `quarantine`, `cron: '0 6 * * 1'` for `scheduled_registration`, `workflow_dispatch` with `confirm_order=true`) and `concurrency` are in `.github/workflows/tests.yml`.

`scheduled_registration` is a **supplementary controlled state-changing job**. It has its own policy key with these values: CI summary, detailed report, separate sanitized dashboard record, metadata/JUnit 90 days, detailed artifacts 14 days, history 180 days, only a safe text summary (R-ART-02), and notification `on_failure` to `project-private-test-alerts`. An uncertain result is handled under R-STATE-05.

### 6.3 Metrics and Allure dashboard

Allure Report 3 is the selected dashboard generator because the `allure-pytest` adapter supplies pytest results and Report 3 provides run history, status changes, retries, and duration trends without a dedicated server. Allure does not render custom triage and maintenance aggregates automatically: `scripts/build_dashboard_metrics.py` therefore creates `dashboard-metrics.json` and a static `metrics.html` view, linked from the README and the published dashboard. The dashboard is not the source of truth for sensitive artifacts; sanitized pipeline output is. Publication to GitHub Pages follows R-REP-02; the detailed report stays in CI.

| Metric | Question | Required data and source | Where displayed | Who reviews it and when | Threshold and action |
| --- | --- | --- | --- | --- | --- |
| PR smoke feedback time | Does the PR author receive a result in time? | `pipeline_started_at`, `pipeline_finished_at`, suite, and outcome from GitHub Actions; `run-metadata.json` | Pipeline summary; trend in `metrics.html` (Allure shows test durations, not pipeline duration) | PR author immediately; test owner in sprint review | Target is within 10 minutes; above 10 minutes creates a performance task, first moving broad combinations from PR to API/nightly coverage; above 15 minutes the CI run is red (R-PAR-05) |
| Test stability | How many runs or tests are falsely unstable? | Per-test status and retry from Allure/JUnit; stable test ID, category, and state from triage records (R-EVID-01) | Allure history, retry trend, and `metrics.html` | Test owner after a nightly failure and in monthly review | Confirmed false failures / all test executions in `pr_smoke` and `nightly` below 2% monthly; exceeding the quarantine threshold is handled by R-RETRY-05 |
| Regressions found | Do scenarios catch critical problems before submission? | `application` category, stable test ID, and suite from triage records (R-EVID-01); priority/risk area from the test markers and issue link | Count of confirmed application defects by priority in `metrics.html` | Project author after each confirmed failure | A confirmed critical application defect blocks submission, creates or updates a ticket, and states impact in the summary |
| Failure-analysis time | Does the report enable a timely cause decision? | Failure time from `run-metadata.json`; first-triage UTC time and category from triage records (R-EVID-01); CI-artifact link | Trend and count of untriaged failures in `metrics.html`; CI summary of the specific run | Test owner after every failure | Without a classification by the next working day, the failure escalates as `awaiting_analysis`; review report readability and availability of safe artifacts |
| Maintenance cost and team confidence | Does automation provide value relative to its maintenance, and is it used for decisions? | Maintenance minutes and decision from `data/maintenance-records.jsonl`; moved/removed-test count and submission decision | Monthly summary in `metrics.html` | Project author in retrospective; Product Owner at the submission decision (6.5) | If maintenance persistently outweighs value, fix the test, move it to API/nightly coverage, or remove it after a documented decision (R-RETRY-07) |

#### R-EVID rules: triage and maintenance evidence

Three metrics (stability, regressions found, analysis time) and the maintenance metric depend on manually recorded evidence. Therefore who writes it, when, and how is defined, and missing records are made visible.

- **R-EVID-01 – triage:** The result owner under 6.2 (PR author for `pr_smoke`, test owner for `nightly` and `scheduled_registration`, project author for `pre_submission`) writes a record by the next working day after the failure at the latest. It is written through the manually triggered workflow `.github/workflows/record-triage.yml` (`workflow_dispatch` with a form: `run_id`, suite, stable test ID, category, `flaky`/`not_flaky`). The workflow runs `scripts/record_triage.py`, which adds the UTC time of the workflow run as the first-decision time and commits the record directly to `triage-records.jsonl` on the unprotected `evidence` branch (`permissions: contents: write`, `concurrency: evidence`). It does not open a PR, because a PR opened with `GITHUB_TOKEN` triggers no workflows and its required checks would never run. The same script can be run locally with `--push`. The CI summary of every failed run contains a reminder with the `run_id` for this form.
- **R-EVID-02 – maintenance:** The PR author who fixes, moves, removes, or, after analysis, explicitly keeps a test writes a record to `data/maintenance-records.jsonl` in the same PR through `scripts/record_maintenance.py`. `.github/pull_request_template.md` contains the checkbox “test change has a maintenance record”; the reviewer checks it.
- **R-EVID-03 – permitted fields:** `record_triage.py` writes only `run_id`, first-decision UTC time, suite name, stable test ID, category (`application`, `test`, `data`, `environment`, `infrastructure`), and `flaky`/`not_flaky` state. `record_maintenance.py` writes only month, stable test ID, maintenance minutes, and decision (`fixed`, `moved`, `removed`, `kept`). Both scripts reject an email, URL, error-message text, personal data, and an unknown field.
- **R-EVID-04 – completeness check:** During `publish-dashboard`, `scripts/build_dashboard_metrics.py` compares failed tests from sanitized results with triage records from the `evidence` branch and shows in `metrics.html` the count of untriaged failures older than one working day. It sends only aggregates to the dashboard, never individual evidence rows. The project author reviews untriaged failures in the monthly review and before `pre_submission`; an untriaged critical failure means a “do not submit” recommendation (6.5).

### 6.4 Sensitive data, access, and retention

The read-only API key, dedicated-account password, CI token, webhook URLs, cookies, session tokens, and `storage_state` are secrets. The dedicated-account email, unique registration email, date of birth, address, postcode, and any data from another customer account are personal or sensitive test data. The shared instance also creates a risk of capturing data belonging to other course participants. Retention per suite is defined in 6.2.

#### R-ART rules: artifacts, sensitive data, and access

| ID | Leak source | Mandatory control |
| --- | --- | --- |
| R-ART-01 | Recording artifacts in general | Screenshot, video, trace, and network recording are globally `off` in `config/settings.py` and `pytest.ini`. Tests with the `login`, `registration`, `account`, `checkout`, and `order_confirmation` markers always require the `sensitive_artifacts_disabled` fixture, which creates a context without recording before navigation; never rely on later sanitization. |
| R-ART-02 | Sensitive scenarios | Instead of recording artifacts, the test attaches a safe text summary: named step, status, anonymized URL, and `run_id`. |
| R-ART-03 | Non-sensitive scenarios | Only the `non_sensitive_failure_artifacts` fixture may enable screenshot, video, DOM snapshot, console log, and sanitized network log before navigation for a `catalog` or `cart` marker. They are retained only for a failed test or retry as a CI artifact, which is public under R-ART-09. |
| R-ART-04 | Playwright trace | Trace is neither retained nor uploaded, because the repository is public (R-ART-09); the project therefore contains no trace sanitization script. If the repository ever becomes private, trace may be uploaded only for a scenario under R-ART-03 after a script inspecting the trace archive itself for request/response bodies, network headers, cookies, secrets, and personal data has been implemented and tested. When that script is unavailable or its check fails, the trace is not uploaded. |
| R-ART-05 | Network/browser logs, HAR, and API diagnostics | Do not retain request/response bodies or headers. Permit only method, endpoint without query string, HTTP status, timing, and error type. Drop `Authorization`, `Cookie`, `Set-Cookie`, and every secret value before writing. |
| R-ART-06 | Pytest parameters, Allure titles, steps, assertion messages, and exceptions | Do not pass an email, password, token, or address in titles or steps; use a non-personal alias such as `dedicated-customer`. Allure `MASKED` is insufficient because the value can remain in raw `allure-results/`; never write a secret to results. |
| R-ART-07 | `storage_state`, cookies, and local browser files | Never commit, attach to Allure, or upload as an artifact or cache. `../.gitignore` includes `storage_state/`, `playwright/.auth/`, `allure-results/`, `allure-report/`, `test-results/`, `playwright-report/`, traces, videos, and screenshots. |
| R-ART-08 | API responses and shared-instance data | Do not send XML/JSON responses, DOM snapshots, or attachments to the published dashboard or any other published output (R-REP-02). Reading `customers` is restricted by R-API-04. |
| R-ART-09 | Public repository: logs, summaries, artifacts, and the dashboard | The repository is public (4.7), so anyone can read Actions logs and job summaries and download artifacts. Everything a workflow writes must therefore be safe to publish: sensitive scenarios produce only the safe text summary (R-ART-02); catalogue and cart artifacts capture only public pages without a signed-in user; trace is not uploaded (R-ART-04); secrets are masked and never printed. The dashboard and summaries are public and satisfy R-REP-02. An unguessable URL is not access control. If the repository ever becomes private, GitHub Pages requires a paid plan. |

### 6.5 Application state and submission decision

The manually triggered `pre_submission` suite summary is the release-verification equivalent for this project; it is not an e-shop release because the application deployment and pipeline are unavailable. The `order_confirmation` test runs under R-STATE-03. The project author receives a CI summary and one notification linking to the detailed report and the sanitized dashboard. The summary contains:

- results of the critical tests (`p1` marker) and of scenarios changed since the last successful `pre_submission` run (`git diff --name-only <SHA of the last successful pre_submission>..HEAD -- tests/`; on the first run, all tests),
- the controlled order journey result, if it was run,
- new, repeated, quarantined, and untriaged tests with their cause classification,
- known open issues and their impact,
- an explicit list of untested areas: uncontrolled external payments and email, the full account scope, unverified shipping/payment combinations, and quarantined scenarios.

The recommendation is **“submit”** only when all critical tests pass, no confirmed critical application defect exists, no failure lacks classification, and mandatory data/environment prerequisites are met. **“Submit with reservations”** requires a visible non-blocking risk and justification. **“Do not submit”** applies to a failed critical suite, a confirmed critical application defect, a missing mandatory run (a green `pr_smoke` on the tested SHA and a `nightly` run no older than 24 hours), or an untriaged critical failure. `scripts/evaluate_pre_submission.py` produces the recommendation in the CI summary; the final decision remains with the project author.

#### Summary for a role outside the team

The result also concerns a role outside the test team: the **e-shop Product Owner**, who decides whether the remaining risk can be accepted but has no access to CI or detailed reports. During the course, the instructor represents this role.

- **What they receive:** a short summary in business language: recommendation (submit / with reservations / do not submit), date and test SHA, status of the critical areas from chapter 3 (passed / failed / not tested), count of open risks by category, and the list of untested areas. It contains no error messages, account names, parameterized URLs, or attachments.
- **Where they find it:** at the stable address `pre-submission/latest.html` on GitHub Pages next to the dashboard; older summaries remain at `pre-submission/<date>-<run_id>.html` for the history retention period. The link is in the README.
- **How it is created and delivered:** besides the CI summary, `scripts/evaluate_pre_submission.py` creates this page from allowlisted fields only; it is published under R-REP-02. A notification to the `eshop-stakeholders` target contains only the recommendation and the link (R-REP-04, R-REP-05); without a configured webhook, the project author shares the link.

## Appendix A: Current application state and open findings

This appendix records the state observed during manual exploration in October and November 2026. It is neither a confirmed defect list nor an immutable part of the strategy; update it when the application changes or requirements become available.

| Area | Verified observation | Impact on further analysis and automation |
| --- | --- | --- |
| Language and currency | The default language in a private browser window is English (`/en/`), and Czech is available at `/cs/`. Language selection persisted in a regular profile even after cookies and cache were cleared. Available currencies are CZK, EUR, and USD. | Tests must start in an isolated browser context and set language/currency explicitly (R-PAR-01). Expected localisation and currency values come from the recorded baseline (R-PRE-03). |
| Catalogue and product detail | Categories, search, product details, variants, discounts, and cart are available. Product images are currently displayed on cards and product details. Some products have combinations (sweater: size; framed poster: dimension 40x60, 60x90, 80x120 cm), others have quantity only (mug). The UI does not display stock. The sweater URL slug (`brown-bear-printed-sweater`) differs from its name (Hummingbird Printed Sweater). The T-shirt and sweater show a -20% discount with the original price struck through. Snapshot from 27 Nov 2026 (default variant): sweater Kč43.44 → Kč34.75, €1.79 → €1.43, $1.97 → $1.58; framed poster Kč35.09, €1.44, $1.59; mug Kč14.40, €0.59, $0.65. The price depends on the poster dimension (80x120 cm: Kč95.59) but not on the sweater size (S and L: Kč34.75). The URL contains `id_product-id_product_attribute` (for example `2-11` = sweater L, `4-18` = poster 80x120 cm), matching the combination IDs in the API. The poster description refers to another product ("The best is yet to come!"). On 30 Nov 2026, product images loaded, but the manufacturer logo image on the product detail did not. | Cover product discovery, variant, price, and image loading in a representative scenario. Treat earlier image unavailability as a temporary observation, not a confirmed defect; the image-loading check covers product images only, not the manufacturer logo or reassurance icons. The initial dataset should contain one product with a combination and one without, and one discounted product; the snapshot is a candidate for the R-PRE-03 baseline, and the price is recorded per variant. The IDs in the URL are used only for pairing with the API and for navigation, not as UI selectors; the product description is not an oracle. Stock is verified only through the API (`product_in_stock`); the slug is not an oracle. |
| Localisation | The Czech version contains untranslated English text, for example category names or information-block content. In Czech checkout, the carrier names ("Click and collect", "My carrier") and the reassurance blocks remain in English. The price format depends on the language: Czech `1,43 €`, English `€1.43`. On 30 Nov 2026, the Czech UI with CZK showed the sweater as `34,75 Kč` (English `Kč34.75`). | Translation completeness is a separate localisation and UX scope; automate only a stable, predefined set of critical texts. Record the expected currency format per language and currency in `locale-expectations.json`. |
| Registration and customer data | The UI specifies `MM/DD/YYYY` for birth date; other manually tried formats were rejected. Multiple mandatory consents may be validated at once. On 27 Nov 2026, registration with `test@example.com` succeeded without email confirmation. | Confirm acceptance criteria for date format/boundaries, consent rules, and error presentation. Use both positive and negative validation scenarios. |
| Address | The state selector contains US states and appears before the separate country selector; postcode validity depends on the chosen country. On 30 Nov 2026 in guest checkout: a Czech postcode must have the format `NNN NN` (`11000` was rejected with a field error), and a state is required for the United States only. The mandatory consents in the guest personal-information step are native HTML5 `required` fields, so the form is not submitted without them. | Confirm country, state, and postcode dependencies and their selection order; include them in address and checkout tests. |
| Checkout and payment | Offline methods (check, bank wire, cash on delivery) appeared in some guest and authenticated flows, and an order could be created. Method availability varied between flows. A test payment gateway was not verified. On 27 Nov 2026, the guest flow and the flow with registration during checkout, both with a Czech address and CZK, offered the same methods: shipping "Click and collect" (free) and "My carrier" (Kč8.47 tax incl.); payment by check (payee `TEST_DO_NOT_PAY`), bank wire, and cash on delivery. PLACE ORDER requires accepting the terms of service. On the same day, for other delivery countries (English, CZK): United States – only "My carrier" (Kč7.00), cart without tax (sweater subtotal Kč28.72, i.e. Kč34.75 / 1.21), message that no payment method is available; France – "My carrier" (Kč8.47 tax incl.) and "Click and collect" (free), cart with tax as for CZ, no payment method; United Kingdom – no carrier available for the delivery address, the payment step cannot be opened. A quick check did not show the delivery country changing the language or currency. The Czech UI (`/cs/`) with EUR and a Czech address offered the same methods: "Click and collect" ("Osobní odběr v prodejně", free) and "My carrier" ("Doručení následující den!", 0,35 € tax incl.); payment "Platba šekem", "Zaplatit bankovním převodem", and "Zaplatit hotově při doručení"; sweater subtotal 1,43 €; ZADAT OBJEDNÁVKU requires accepting the terms. The Czech UI with USD and a Czech address offered the same methods: My carrier 0,38 $ tax incl., sweater subtotal 1,58 $. | Do not infer a rule from an individual flow. The 27 Nov 2026 observations are the first baseline for CZ + CZK (English UI, guest and registered customer), CZ + EUR, and CZ + USD (Czech UI); for a Czech address, the methods offered did not depend on language or currency. An order can currently be completed only with a Czech address; the order-review and R-STATE-03 scenarios use it. US, FR, and UK are negative scenarios: a visible message and PLACE ORDER unavailable (no order is created). Whether prices include tax depends on the delivery country; record subtotal and shipping per country as a baseline (R-PRE-03). For each critical checkout combination, record the offered shipping and payment methods as a baseline (R-PRE-03); choose the combinations using a risk-based/pairwise approach. |
| Customer account | The account includes profile information, addresses, order history/details, credit slips, wishlists, GDPR data, and notifications. | Controlled registration and sign-in using a dedicated account are in scope; the remaining account functions are outside this course automation. |
| Shared environment and orders | The instance is shared with other course participants. The instructor confirmed that it will not be reset during the course and that users and orders will not be cleaned. No further store changes are planned; the repaired images were the final migration-related intervention. | A test must not modify a shared product or stock setting; persistent state is created only by the R-STATE exceptions and the guest records accepted under R-STATE-01. Every R-STATE-03 order decreases stock by one unit, which `min_stock` covers (4.3). |
| Read-only Webservice API | Authenticated `GET /api/` returns `200` and permits GET only. Confirmed resources are `carriers`, `categories`, `combinations`, `countries`, `currencies`, `customers`, `manufacturers`, `product_option_values`, `product_options`, `products`, `search`, and `stock_availables`. | API tests can verify catalogue, variants, stock, and reference data under R-API; `customers` is excluded (R-API-04). No API write or cleanup is possible. |
| Product and stock API | `GET /api/products` returns active state, price, and localised product names. The `stock_availables` schema contains `id_product`, `id_product_attribute`, `quantity`, `depends_on_stock`, and `out_of_stock`. On 27 Nov 2026: sweater (2) total 2094, combinations 9/10/11/12 = 1194/300/300/300; poster (4) total 1498, combinations 16/17/18 = 898/300/300; mug (6) 253 without combinations. The total in the `id_product_attribute = 0` row equals the sum of the combinations. All rows have `out_of_stock = 2` (the store's default setting, which the API does not expose). | The `product_in_stock` fixture can verify a concrete product and variant before a UI scenario. Stock is far above `min_stock`; the behaviour at zero stock is unknown, so `min_stock` remains in place. Price comparison with UI is excluded by R-API-05. |
| Checkout network behaviour | Two HAR recordings confirmed English guest checkout with a currency switch, Czech address, and offline payment through order confirmation. Shipping and variant-group identifiers differed between runs. Three reassurance SVG icons failed repeatedly. The reassurance blocks in checkout show the placeholder text "(edit with the Customer Reassurance module)". | A checkout test must not use internal shipping or variant-group identifiers as selectors or fixed expectations. The icon defect and the placeholder text are separate, non-blocking findings, not a reason to fail purchase smoke tests. |
