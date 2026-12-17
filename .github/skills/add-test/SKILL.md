---
name: add-test
description: Add a new UI or API test to this PrestaShop project according to the binding strategy (markers, layers, data, R-* rules). Use when asked to add, write, or extend an automated test.
---

# Add a new test

The binding source is `docs/test-automation-strategy-prestashop.md`; rule IDs below refer to it. If a step conflicts with the strategy, the strategy wins: stop and ask.

## 1. Before writing code

1. Name the one behaviour and its expected result (4.5 rule 1). Map it to a chapter 3 risk area and priority (`p1`/`p2`).
2. Choose the level (4.5 rule 5): read-only API for data and prerequisites, UI for customer behaviour.
3. Check the prerequisites (R-PRE): the product, variant, stock, or reference value must be recorded in `data/*.json` with its baseline. Do not invent expected values; if the baseline is missing, stop and ask.
4. Check the state rules (R-STATE): a regular suite never creates an account or order. Registration and order confirmation belong only to their dedicated jobs.

## 2. Where the code goes (4.1, 4.4)

| Part | Location | Contains |
| --- | --- | --- |
| Test | `tests/ui/test_<area>.py` or `tests/api/test_<area>_api.py` | Arrange–Act–Assert, business assertions (`expect`/`assert`), markers |
| Page object | `pages/<area>_page.py`, `pages/components/<name>_component.py` | Locators and actions only; no `expect`, test data, or fixed waits |
| Flow | `flows/<name>_flow.py` | Only on the second real use of the same steps |
| Data | `data/*.json` + schema in `data/schemas/` | Recorded baseline values |
| API access | `PrestaShopWebserviceClient` only | GET only, key in the `Authorization` header (R-API) |

Configuration (URLs, timeouts, domains) comes from `config/`; never hard-code it (4.3).

## 3. Test rules

- Markers: exactly one area marker, one priority marker, and, outside the R-STATE exceptions, one suite marker (`smoke` or `regression`). New markers must be registered in `pytest.ini`.
- Name: `test_<behaviour>`, for example `test_guest_customer_can_review_checkout_with_bank_transfer`.
- UI: an explicit `/en/` or `/cs/` URL; the isolated browser context from fixtures (R-PAR-01); stable selectors, no `nth-child` or localised text in functional tests.
- Assertions verify business content (product, variant, quantity, price), not only visibility (4.5 rule 3).
- Forbidden (R-RETRY): `wait_for_timeout`, `time.sleep`, test-level retry, `skip`/`xfail` to hide a failure, broad `except`.
- Sensitive data (R-ART): no email, `ps-reg-`/`ps-guest-` prefixes, confirmation fragments, or secrets in parametrized values, test titles, logs, or attachments. Sensitive scenarios use `sensitive_artifacts_disabled`.

## 4. Verify

Run with temporary outputs so the local `allure-results` stays untouched:

```powershell
$t = Join-Path $env:TEMP 'ps-new'
.\.venv\Scripts\python.exe -m pytest tests\ui\test_<area>.py -k <name> "--alluredir=$t\allure" "--output=$t\out" "--junitxml=$t\junit.xml" "--html=$t\r.html"
.\.venv\Scripts\python.exe -m ruff format . ; .\.venv\Scripts\python.exe -m ruff check . ; .\.venv\Scripts\python.exe -m mypy
```

Definition of Done (4.7): the 4.4 and 4.5 checklists pass; the test fails when one expected value is deliberately broken (then revert); it passes 5 consecutive nightly runs before joining a blocking suite.

## 5. Hand over

- Commit locally only; the repository owner pushes and opens the PR (AGENTS.md).
- If the change fixes, moves, removes, or keeps an existing test, add a maintenance record (R-EVID-02): `python -m scripts.record_maintenance --junit-id '<classname>::<name>' --minutes <n> --decision fixed|moved|removed|kept`.
- Log AI work in `docs/ai-agent-log.md`.
