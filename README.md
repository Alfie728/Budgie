# Budgie

A personal finance agent for one person running their own copy. It reads the two files a bank gives you, the NetBank export and the statement PDF, and answers questions about your money.

Budgie is being built in milestones. This is Milestone 1, the skeleton and the importer. The full design is in [`docs/design.md`](docs/design.md), and its words are defined in [`GLOSSARY.md`](GLOSSARY.md).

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

## Import a bank file

```sh
make import FILE=backend/tests/fixtures/netbank_12_rows.csv
```

This imports one NetBank export and prints counts only: rows in the file, new, already stored, and any gap in the balance chain. It never prints a transaction, and it leaves your file where it is. Importing the same file twice, or next week's overlapping export, adds only what is new.

The same command takes a statement PDF:

```sh
make import FILE=<path to a statement PDF>
```

A statement adds the purchase date and the raw description to transactions already stored, so import the export that covers it first. It never creates a transaction. It is refused, and nothing changes, unless at least 95% of its rows inside the stored dates match stored transactions: that is how Budgie knows the statement belongs to this account without keeping an account number. Rows older or newer than the stored dates are counted as ignored. If a later export stores those dates, import the same statement again and it enriches them. The PDF is read in memory and never written to disk.

## Settings

Budgie runs on one of two profiles. `synthetic` is the default and holds made-up data. `real` holds your own bank data, and reaching it takes two deliberate steps: an address for the real database in `.env`, and `PROFILE=real` on the command, as in `make import FILE=<path> PROFILE=real`.

[`.env.example`](.env.example) lists the four settings. Copy it to `.env` to change one.

## Your bank files

Keep them in `data/`, which is gitignored. Every `.csv` and `.pdf` outside the test fixtures folder is ignored too, so a real export cannot be committed by accident. Everything in this repo is synthetic.
