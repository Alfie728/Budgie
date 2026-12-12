# Budgie's commands. Each one is described in README.md.

# The profile comes from the command line only: `make dev PROFILE=real`.
# A PROFILE variable in the shell and a BUDGIE_PROFILE line in .env are both
# ignored here, so a plain `make` command never reaches real data.
PROFILE := synthetic
export BUDGIE_PROFILE := $(PROFILE)

# Settings come from .env when there is one. Values in the shell win over it.
UV_RUN := uv run --directory backend $(if $(wildcard .env),--env-file $(CURDIR)/.env)

.PHONY: db dev test lint

db: ## Start Postgres in Docker and wait until it accepts connections
	docker compose up --detach --wait db

dev: db ## Start Postgres and run the migrations
	$(UV_RUN) budgie migrate

test: db ## Start Postgres if needed and run the tests
	$(UV_RUN) pytest

lint: ## ruff and mypy
	$(UV_RUN) ruff check
	$(UV_RUN) ruff format --check
	$(UV_RUN) mypy
