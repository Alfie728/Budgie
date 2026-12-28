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

.PHONY: db dev test lint synth import categorise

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

SYNTH_DIR := data/synthetic
PERSONA := fortnightly
SYNTH_OUT := $(SYNTH_DIR)$(if $(filter weekly monthly,$(PERSONA)),-$(PERSONA))

synth: ## Write a synthetic export, statements and answer key for the selected persona
	$(BUDGIE) synth --out "$(CURDIR)/$(SYNTH_OUT)" --persona "$(PERSONA)" $(if $(SEED),--seed $(SEED)) $(if $(AS_OF),--as-of $(AS_OF))

# With no FILE, the synthetic profile imports what `make synth` wrote. The real profile
# always needs a FILE, which can be a folder.
IMPORT_PATH = $(or $(FILE),$(if $(filter real,$(PROFILE)),,$(SYNTH_DIR)))

# The real profile has its own database, so only the synthetic one needs Docker.
# The recipe is not echoed, because a bank file's name can carry an account number.
import: $(if $(filter real,$(PROFILE)),,db) ## Import a bank file, or a folder of them, and print counts
	@test -n "$(IMPORT_PATH)" || { echo "Usage: make import FILE=<file or folder> [PROFILE=real]"; exit 2; }
	@$(BUDGIE) import "$(IMPORT_PATH)"

# Only an explicit command line argument enables live tagging.
override TAGGING_FLAGS :=
ifeq ($(origin LIVE),command line)
ifeq ($(LIVE),1)
override TAGGING_FLAGS := --live
endif
endif
categorise: $(if $(filter real,$(PROFILE)),,db) ## Apply local rules or opt in with LIVE=1
	@$(BUDGIE) categorise $(TAGGING_FLAGS)

# No ambient shell variable can allow provider calls or trace uploads.
override EVAL_FLAGS :=
ifeq ($(origin LIVE):$(LIVE),command line:1)
override EVAL_FLAGS += --live
endif
ifeq ($(origin UPLOAD):$(UPLOAD),command line:1)
override EVAL_FLAGS += --upload
endif

.PHONY: replay eval-check eval record contract eval-sync
eval-check: ## Verify the answer key and ten planted mistakes offline
	uv run --directory backend --no-env-file python -m evals check

override EVAL_SIZE :=
ifeq ($(origin CALL_SIZE):$(CALL_SIZE),command line:25)
override EVAL_SIZE := --call-size 25
endif

replay: ## Replay synthetic smoke cases offline against the test Postgres server
	uv run --directory backend --no-env-file python -m evals replay

eval: ## Measure the synthetic development split with explicit LIVE=1
	$(UV_RUN) python -m evals development $(EVAL_FLAGS) $(EVAL_SIZE)

eval-sync: ## Mirror the synthetic dataset with explicit UPLOAD=1
	$(UV_RUN) python -m evals sync $(EVAL_FLAGS)

.PHONY: judge-check
judge-check: ## Count the calls to calibrate the judge, or run it with explicit LIVE=1
	$(UV_RUN) python -m evals.judge calibrate $(EVAL_FLAGS)

record contract: ## Explicitly record development replies or check both model jobs
	$(UV_RUN) python -m evals $@ $(EVAL_FLAGS)
