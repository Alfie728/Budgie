# Budgie's commands. Each one is described in README.md.

# The profile comes from the command line only: `make dev PROFILE=real`.
# A PROFILE variable in the shell and a BUDGIE_PROFILE line in .env are both
# ignored here, so a plain `make` command never reaches real data.
PROFILE := synthetic
export BUDGIE_PROFILE := $(PROFILE)

# Settings come from .env when there is one. Values in the shell win over it.
ENV_FILE := $(if $(wildcard .env),--env-file $(CURDIR)/.env)
# The checks run inside backend/. The command line runs from here, so FILE can be a relative path.
UV_RUN := uv run --directory backend $(ENV_FILE)
BUDGIE := uv run --project backend $(ENV_FILE) budgie

.PHONY: db dev test lint import

db: ## Start Postgres in Docker and wait until it accepts connections
	docker compose up --detach --wait db

dev: db ## Start Postgres and run the migrations
	$(BUDGIE) migrate

test: db ## Start Postgres if needed and run the tests
	$(UV_RUN) pytest

lint: ## ruff and mypy
	$(UV_RUN) ruff check
	$(UV_RUN) ruff format --check
	$(UV_RUN) mypy

# The real profile has its own database, so only the synthetic one needs Docker.
# The recipe is not echoed, because a bank file's name can carry an account number.
import: $(if $(filter real,$(PROFILE)),,db) ## Import one bank file and print its counts
	@test -n "$(FILE)" || { echo "Usage: make import FILE=<path> [PROFILE=real]"; exit 2; }
	@$(BUDGIE) import "$(FILE)"
