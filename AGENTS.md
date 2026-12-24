# AGENTS.md

This repository holds one OpenClaw skill, `hacker-news-search`, and the tooling
that checks and publishes it. Read this file before changing anything.

## Layout

- `skills/hacker-news-search/` is the skill. **Only this folder is published to
  ClawHub**, so keep everything a user needs inside it and nothing else.
  - `SKILL.md` tells an agent when and how to use the skill.
  - `scripts/hn_search.py` is the helper. Standard library only.
- `tests/` holds the tests and `check_skill.py`, which checks the skill folder.
- `.github/workflows/` holds CI and the release workflow.

## Rules

- The helper is read-only. It must never post, vote, log in or write files.
- Keep it standard library only. Adding a dependency to the skill needs a reason.
- A failed lookup must return an `error`, never an empty result.
- Write plain language in `SKILL.md` and the docs. Keep Google-style docstrings
  with arguments, returns, raises and an example.
- Tests use fake responses only. No test may touch the network or an account.
- Never commit tokens, `.env` files or real account details.

## Commands

- `make install` installs the locked tools.
- `make check` runs the fast checks: Ruff, `ty`, Zizmor and the skill check.
- `make verify` runs everything CI runs.
- `make fix` applies Ruff's fixes and formatting.

Run `make verify` before opening a pull request.

## Workflows and releasing

- Pin every action to a version, and pin ClawHub's reusable workflow to an exact
  commit. Review the diff before moving a pin.
- Publishing needs the `CLAWHUB_TOKEN` repository secret. Do not create, read,
  print or rotate it. A person does that. See `RELEASING.md`.
- Never push a version tag or publish without explicit human approval.
