# AGENTS.md

Instructions for AI coding agents working in this repository.

## Source of truth

- The binding specification is [`docs/test-automation-strategy-prestashop.md`](docs/test-automation-strategy-prestashop.md).
- Follow its decisions (structure, layers, data, configuration, CI/CD, reporting, artifacts) instead of generic templates.
- Reference binding rules by their IDs (`R-API`, `R-PRE`, `R-STATE`, `R-RETRY`, `R-PAR`, `R-REP`, `R-EVID`, `R-ART`). If something is unclear or contradictory, stop and ask instead of guessing.

## Architectural rules (summary)

Short reminders only; the wording in the strategy's home section prevails.

- **Structure and layers (4.1, 4.4, 4.5):** tests hold business assertions and markers; page objects hold locators and actions only (no `expect`, test data, or fixed waits); flows are added only on the second real use. Introduce folders from 4.1 only when they have a concrete first use.
- **Configuration (4.3):** `config/environments.py` (only `TEST_ENV=training`), `config/settings.py` (timeouts, registration domain, lazy required-variable checks), `config/reporting_policy.py` (single source of reporting rules, R-REP-01). Never hard-code URLs, timeouts, or retention elsewhere.
- **Markers (4.4):** every UI and API test has one area marker, one priority marker (`p1`/`p2`), and – outside the R-STATE exceptions – one suite marker (`smoke`/`regression`); a quarantined test additionally has `quarantine`. Unit tests carry no markers. All markers are registered in `pytest.ini` with `--strict-markers`.
- **R-API:** only `PrestaShopWebserviceClient` talks to `/api/`; GET only; key in the `Authorization` header only; no `customers`/addresses/orders without approval.
- **R-PRE:** a scenario joins a suite only with recorded prerequisites; expected values come from the recorded baseline.
- **R-STATE:** regular suites never create accounts or orders; registration and order confirmation only in their dedicated jobs, never retried after submission.
- **R-RETRY:** no test-level retry, no `wait_for_timeout` or fixed delays; only the infrastructure retry wrapper; quarantine is a visible job, not `skip`/`xfail`.
- **R-PAR:** isolated browser context per test, explicit `/en/` or `/cs/`; UI serial by default; API parallel with at most 4 workers; dedicated account never used concurrently.
- **R-REP / R-EVID:** reporting values come from the reporting policy; only sanitized, allowlisted output is published; triage and maintenance records use the defined scripts and fields.
- **R-ART:** recording artifacts are off by default; sensitive markers use `sensitive_artifacts_disabled`; no trace upload; never write secrets or personal data to results, titles, logs, or artifacts.
## Skills and custom agents

- `.github/skills/add-test/SKILL.md` – procedure for adding a new test under these rules.
- `.github/agents/ci-triage.agent.md` – read-only agent that proposes a first triage decision (R-EVID-01) from local sanitized CI output; the tester records the decision herself.

## Git and GitHub

- Never run `gh` and never use GitHub tools (e.g. `create_pull_request`, `create_issue`, GitHub MCP tools).
- Never run `git push`, `git pull`, `git fetch`, or any other command that communicates with GitHub.
- Commit locally only. Pushing and all GitHub settings (secrets, environments, Pages, rulesets, workflow runs) are done exclusively by the repository owner.
- Commit messages contain no `Co-authored-by` or other AI-attribution trailer; AI usage is documented in `docs/ai-agent-log.md`.
- Do not change the git identity (`user.name`, `user.email`) or git credential configuration.

## Secrets and sensitive data

- Never write real credentials, tokens, API keys, or personal data into any file, commit, or log.
- Real values belong only in a local `.env` (never committed) and in CI/CD secrets; `.env.example` contains variable names only.
