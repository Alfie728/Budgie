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

# The chosen date, on the synthetic profile only: `make dev AS_OF=2026-11-30`.
export BUDGIE_AS_OF := $(AS_OF)
# The web app's address. Give each checkout its own PORT and WEB_PORT to run two at once.
PORT := 8000
WEB_PORT := 5173
export PORT WEB_PORT
PNPM := pnpm --dir web

.PHONY: db migrate demo dev web types test test-api test-web test-browser lint lint-api lint-web check
.PHONY: synth import categorise

db: ## Start Postgres in Docker and wait until it accepts connections
	docker compose up --detach --wait db

migrate: db ## Run the migrations on this profile's database
	$(BUDGIE) migrate

# The made-up histories end on 30 November 2026, so the demo has a date of its own.
demo: export BUDGIE_AS_OF := $(or $(AS_OF),2026-11-25)
demo: migrate web ## Load a made-up person with a confirmed budget and open the app
	$(BUDGIE) demo --persona "$(PERSONA)" $(if $(filter 1,$(RESET)),--reset)
	$(BUDGIE) serve --port $(PORT) --open

dev: migrate web/node_modules ## Run the app with live reload, on http://localhost:5173
	@trap 'kill 0' EXIT INT TERM; \
	$(BUDGIE) serve --port $(PORT) --reload & \
	$(PNPM) dev & \
	wait

web/node_modules: web/package.json web/pnpm-lock.yaml
	$(PNPM) install --frozen-lockfile
	@touch $@

web: web/node_modules ## Build the web app into web/dist
	$(PNPM) build

types: web/node_modules ## Generate the web app's types from the API
	@$(BUDGIE) api-description > web/generator/api.json
	@pnpm --dir web/generator --silent generate api.json -o ../src/api/types.ts

test: test-api test-web test-browser ## Every test. Starts Postgres if it is not running

test-api: db
	$(UV_RUN) pytest --ignore tests/browser

test-web: web/node_modules
	$(PNPM) test

test-browser: db web
	$(UV_RUN) playwright install chromium
	$(UV_RUN) pytest tests/browser

lint: lint-api lint-web ## ruff, mypy and pyright, then the web checks

lint-api:
	$(UV_RUN) ruff check
	$(UV_RUN) ruff format --check
	$(UV_RUN) mypy
	$(UV_RUN) pyright

# The last step fails when the committed types no longer match the API.
lint-web: web/node_modules
	$(PNPM) lint
	$(PNPM) format:check
	$(PNPM) typecheck
	@$(BUDGIE) api-description > web/generator/api.json
	@pnpm --dir web/generator --silent generate api.json -o types.ts > /dev/null
	@diff web/generator/types.ts web/src/api/types.ts > /dev/null \
		|| { echo "web/src/api/types.ts is out of date. Run make types."; exit 1; }

check: lint test ## Everything GitHub checks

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
eval-check: ## Verify both answer keys and their planted mistakes offline
	uv run --directory backend --no-env-file python -m evals check
	uv run --directory backend --no-env-file python -m evals.questions check

override EVAL_SIZE :=
ifeq ($(origin CALL_SIZE):$(CALL_SIZE),command line:25)
override EVAL_SIZE := --call-size 25
endif

replay: ## Replay synthetic smoke cases offline against the test Postgres server
	uv run --directory backend --no-env-file python -m evals replay
	uv run --directory backend --no-env-file python -m evals.questions replay

eval: ## Measure the synthetic development split with explicit LIVE=1
	$(UV_RUN) python -m evals development $(EVAL_FLAGS) $(EVAL_SIZE)

eval-sync: ## Mirror the synthetic dataset with explicit UPLOAD=1
	$(UV_RUN) python -m evals sync $(EVAL_FLAGS)

# Low or medium effort, and one trial while developing: `make questions EFFORT=low TRIALS=1`.
override QUESTION_FLAGS :=
ifeq ($(origin EFFORT),command line)
override QUESTION_FLAGS += --effort "$(EFFORT)"
endif
ifeq ($(origin TRIALS),command line)
override QUESTION_FLAGS += --trials "$(TRIALS)"
endif
.PHONY: questions judge-review
questions: ## Count the calls for the 20 chat questions, or ask them with explicit LIVE=1
	$(UV_RUN) python -m evals.questions run $(EVAL_FLAGS) $(QUESTION_FLAGS)

judge-review: ## Agree or disagree with what the judge said about the last run
	$(UV_RUN) python -m evals.questions review

.PHONY: judge-check
judge-check: ## Count the calls to calibrate the judge, or run it with explicit LIVE=1
	$(UV_RUN) python -m evals.judge calibrate $(EVAL_FLAGS)

record contract: ## Explicitly record development replies or check both model jobs
	$(UV_RUN) python -m evals $@ $(EVAL_FLAGS)
