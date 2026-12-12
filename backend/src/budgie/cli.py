"""The command line: the only way in until the API arrives in Milestone 3."""

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import psycopg

from budgie import config, db
from budgie.ledger import (
    ImportResult,
    InvalidFile,
    PdftotextMissing,
    StatementRejected,
    UnrecognisedFile,
    import_file,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="budgie", description="Budgie's command line.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="run the migrations on this profile's database")
    import_command = commands.add_parser("import", help="import one bank file and print its counts")
    import_command.add_argument("file", type=Path, help="a NetBank export or a statement PDF")
    args = parser.parse_args(argv)

    try:
        settings = config.load()
    except config.ConfigError as error:
        return _fail(str(error), status=2)

    try:
        with db.connect(settings.database_url) as conn:
            if args.command == "migrate":
                return _migrate(conn, settings)
            return _import(conn, settings, args.file)
    except psycopg.OperationalError as error:
        return _fail(f"cannot reach the {settings.profile} database: {error}")
    except psycopg.errors.UndefinedTable:
        return _fail(
            f"the {settings.profile} database has no tables yet. Run the migrations first."
        )


def _migrate(conn: psycopg.Connection, settings: config.Settings) -> int:
    for name in db.migrate(conn):
        print(f"Ran {name}")
    print(f"The {settings.profile} database is up to date.")
    return 0


def _import(conn: psycopg.Connection, settings: config.Settings, file: Path) -> int:
    """Import one file and print counts only: never a transaction, never the file's name."""
    try:
        data = file.expanduser().read_bytes()
    except OSError as error:
        return _fail(f"cannot read the file: {error.strerror}")

    try:
        result = import_file(conn, _the_account(conn), data)
    except (UnrecognisedFile, InvalidFile, StatementRejected, PdftotextMissing) as error:
        conn.rollback()
        return _fail(str(error))

    kind = "an export" if result.source == "csv" else "a statement"
    if result.already_imported:
        print(f"This exact file was already imported on the {settings.profile} profile.")
        if result.rows_enriched:
            print("This time it enriched rows stored since then.")
        else:
            print("Nothing changed.")
    else:
        print(f"Imported {kind} on the {settings.profile} profile.")
    _print_counts(result)
    return 0


def _the_account(conn: psycopg.Connection) -> int:
    """The installation's one account, created the first time it is needed."""
    row = conn.execute("SELECT id FROM accounts ORDER BY id LIMIT 1").fetchone()
    if row is None:
        row = conn.execute(
            "INSERT INTO accounts (name) VALUES ('Everyday account') RETURNING id"
        ).fetchone()
    assert row is not None
    account_id: int = row[0]
    return account_id


def _print_counts(result: ImportResult) -> None:
    counts = [
        ("First date", _day(result.first_date)),
        ("Last date", _day(result.last_date)),
        ("Rows in the file", result.rows_total),
        ("New", result.rows_new),
        ("Already stored", result.rows_matched),
        ("Enriched", result.rows_enriched),
        ("Unmatched", result.rows_unmatched),
        ("Ignored", result.rows_ignored),
        ("Value Dates left out", result.value_dates_ignored),
        ("Gaps", len(result.gaps) or "none"),
    ]
    for label, value in counts:
        print(f"  {label:<22}{value}")
    for gap in result.gaps:
        print(f"  Rows are missing between {_day(gap.after)} and {_day(gap.before)}.")


def _day(value: date | None) -> str:
    return "none" if value is None else f"{value.day} {value:%b %Y}"


def _fail(message: str, status: int = 1) -> int:
    print(f"budgie: {message}", file=sys.stderr)
    return status
