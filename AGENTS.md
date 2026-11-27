# AGENTS.md

Instructions for AI coding agents working in this repository.

## Source of truth

- The binding specification is [`docs/test-automation-strategy-prestashop.md`](docs/test-automation-strategy-prestashop.md).
- Follow its decisions (structure, layers, data, configuration, CI/CD, reporting, artifacts) instead of generic templates.
- Reference binding rules by their IDs (`R-API`, `R-PRE`, `R-STATE`, `R-RETRY`, `R-PAR`, `R-REP`, `R-EVID`, `R-ART`). If something is unclear or contradictory, stop and ask instead of guessing.

## Git and GitHub

- Never run `gh` and never use GitHub tools (e.g. `create_pull_request`, `create_issue`, GitHub MCP tools).
- Never run `git push`, `git pull`, `git fetch`, or any other command that communicates with GitHub.
- Commit locally only. Pushing and all GitHub settings (secrets, environments, Pages, rulesets, workflow runs) are done exclusively by the repository owner.
- Do not change the git identity (`user.name`, `user.email`) or git credential configuration.

## Secrets and sensitive data

- Never write real credentials, tokens, API keys, or personal data into any file, commit, or log.
- Real values belong only in a local `.env` (never committed) and in CI/CD secrets; `.env.example` contains variable names only.
