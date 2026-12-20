# Budgie

A personal finance agent for one person running their own copy. It reads the two files a bank gives you, the NetBank export and the statement PDF, and answers questions about your money.

Budgie is being built in milestones. The importer and the categorisation step are available. The full design is in [`docs/design.md`](docs/design.md), and its words are defined in [`GLOSSARY.md`](GLOSSARY.md).

## You need

- [Docker](https://docs.docker.com/get-docker/), running
- [`uv`](https://docs.astral.sh/uv/), which installs Python 3.13 for you
- `make`
- `pdftotext`, from `poppler` (Homebrew) or `poppler-utils` (apt)

## Start

```sh
make dev
```

This starts Postgres 17 in Docker on port 5433 and runs the migrations on the synthetic database. Run it again at any time: a migration that has already run is skipped.

## Test

```sh
make test   # every test, against a real Postgres
make lint   # ruff and mypy
```

`make test` starts Postgres if it is not running. GitHub runs the same checks on every push.

## Change the schema

The tables are SQLAlchemy mapped classes, and the migrations are Alembic's, in `backend/migrations/`. After changing a mapped class, draft the migration from it, inside `backend/`:

```sh
uv run alembic revision --autogenerate --rev-id 0003_<name> -m "<what it adds>"
```

Read the draft and correct it by hand, then run `make dev`. A test fails if the migrations and the mapped classes still differ.

## Try it with synthetic data

```sh
make synth    # write a made-up two-year history into data/synthetic/
make import   # import it into the synthetic database
```

`make synth` writes one NetBank export, a statement PDF for each month, and `truth.json`, the answer key listing every invented transaction and what it was planted as. Every name and figure is made up. `make import` with no `FILE` imports that folder: the export first, then the statements, so every card purchase gains its purchase date.

`make synth SEED=2` gives a different history, and the same seed always gives the same files. `make synth AS_OF=2026-03-02` gives the files someone would have on that day. Run it for two Mondays in a row, importing after each, to see overlapping weekly exports add only what is new. The generator refuses to run on the real profile.

The default persona is paid fortnightly on Fridays. `make synth PERSONA=weekly` and `make synth PERSONA=monthly` write separate histories under `data/synthetic-weekly/` and `data/synthetic-monthly/`. Use a fresh synthetic account for each history. The default `make import` still reads only `data/synthetic/`.

### From synthetic files to a confirmed plan

`backend/tests/synth/test_setup.py` runs all three examples offline on isolated accounts. It uses seed 7 and an export as of 16 November 2026. After importing that export, call `synth.setup(session, account_id, persona, as_of)` outside a transaction with the invented identity settings from the test. It runs the scripted tagger and confirms recurring items, the budget and the goal. Commit the confirmations in the caller. The script expects the cases in that fresh export and never reads `truth.json`.

The examples then import the overlapping 25 November export and the October statement twice. Read the saved account with `money.overview(session, account_id, as_of)`. Pass the simulated upload date of the latest new export, keeping it unchanged for a repeat or a late statement. Amounts are in cents. A negative remaining allowance is a shortfall. Check `missing` and `gaps` when safe-to-spend or the projection is unavailable (decisions 112 and 117–120).

## Import a bank file

```sh
make import FILE=backend/tests/fixtures/netbank_12_rows.csv
```

This imports one NetBank export and prints counts only: rows in the file, new, already stored, and any gap in the balance chain. It never prints a transaction, and it leaves your file where it is. Importing the same file twice, or next week's overlapping export, adds only what is new.

The same command takes a statement PDF:

```sh
make import FILE=<path to a statement PDF>
```

`FILE` can also be a folder: every export in it is imported first, then every statement.

A statement adds the purchase date and the raw description to transactions already stored, so import the export that covers it first. It never creates a transaction. It is refused, and nothing changes, unless at least 95% of its rows inside the stored dates match stored transactions: that is how Budgie knows the statement belongs to this account without keeping an account number. Rows older or newer than the stored dates are counted as ignored. If a later export stores those dates, import the same statement again and it enriches them. The PDF is read in memory and never written to disk.

## Categorise an imported history

Run `make dev` to upgrade an existing synthetic database. After an import or a late statement, run `make categorise`. It applies saved corrections, bank rules and merchant lookups locally. It prints pending transaction and failed batch counts. An unresolved debit counts as Uncategorised spending.

Only `make categorise LIVE=1` enables provider calls and tracing. Set `ANTHROPIC_API_KEY` and `LANGSMITH_API_KEY` for that command. Set `BUDGIE_OWNER_NAME` and `BUDGIE_OWNER_ADDRESS` for local identity checks. Use invented details for the synthetic profile. With either identity setting missing, all cases stay local.

Live tagging sends checked merchant names and optional locations, or payees, transfer directions and memos. The trace project is `budgie-synthetic` or `budgie-real` according to the profile. A failed batch stops the command with a nonzero exit status. Rerun to resume from unresolved cases. A live synthetic batch verified structured answers and tracing. Refusal and truncation have only been tested offline.

## Settings

Budgie runs on one of two profiles. `synthetic` is the default and holds made-up data. `real` holds your own bank data, and reaching it takes two deliberate steps: an address for the real database in `.env`, and `PROFILE=real` on the command, as in `make import FILE=<path> PROFILE=real`.

[`.env.example`](.env.example) lists the settings. Copy it to `.env` to change one.

## Your bank files

Keep them in `data/`, which is gitignored. Every `.csv` and `.pdf` outside the test fixtures folder is ignored too, so a real export cannot be committed by accident. Everything in this repo is synthetic.
