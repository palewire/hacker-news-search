.DEFAULT_GOAL := help

UV ?= uv
SKILL ?= skills/hacker-news-search
# uv stops when UV_ENV_FILE names a file that does not exist. Skip dotenv
# loading unless the file uv would read is there.
ENV_FILE := $(or $(UV_ENV_FILE),.env)
RUN = $(UV) run $(if $(wildcard $(ENV_FILE)),,--no-env-file)

.PHONY: help install check verify lint format-check format fix type-check workflow-check skill-check test coverage publish-dry-run hooks clean

help: ## Show available commands
	@awk 'BEGIN {FS = ":.*## "}; /^[a-zA-Z0-9_-]+:.*## / {printf "%-18s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: ## Install locked development dependencies
	$(UV) sync --locked

check: lint format-check type-check workflow-check skill-check ## Run fast, non-mutating checks

verify: check test coverage ## Run every local CI check

lint: ## Check code with Ruff
	$(RUN) ruff check .

format-check: ## Check formatting with Ruff
	$(RUN) ruff format --check .

format: ## Format code with Ruff
	$(RUN) ruff format .

fix: ## Apply Ruff lint fixes and formatting
	$(RUN) ruff check --fix .
	$(RUN) ruff format .

type-check: ## Check static types with ty
	$(RUN) ty check

workflow-check: ## Audit GitHub Actions workflows with Zizmor
	$(RUN) zizmor --offline .github/workflows

skill-check: ## Check the skill folder is complete and safe to publish
	$(RUN) python tests/check_skill.py $(SKILL)

test: ## Run tests
	$(RUN) pytest

coverage: ## Run tests and enforce the coverage floor
	$(RUN) pytest --cov --cov-report=term-missing

publish-dry-run: ## Ask ClawHub what a publish would do (needs the clawhub CLI and a login)
	clawhub skill publish $(CURDIR)/$(SKILL) --slug hacker-news-search --dry-run

hooks: ## Run all pre-commit hooks (may modify files)
	$(RUN) pre-commit run --all-files

clean: ## Remove generated files and caches
	rm -rf .venv .ruff_cache .pytest_cache .coverage htmlcov dist
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
