"""The command line. It also starts the web app."""

import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import uvicorn
from psycopg.errors import UndefinedColumn, UndefinedTable
from pydantic import SecretStr
from sqlalchemy import Engine, text
from sqlalchemy.exc import ArgumentError, OperationalError, ProgrammingError, SQLAlchemyError
from sqlalchemy.orm import Session

from budgie import accounts, api, categorise, config, db, ledger, llm, synth
from budgie.cycles.calendar import Rhythm
from budgie.ledger import (
    ImportResult,
    InvalidFile,
    PdftotextMissing,
    StatementRejected,
    UnrecognisedFile,
    import_file,
)
from budgie.synth import demo

# The files `budgie synth` writes. A run replaces these and leaves anything else alone.
_SYNTH_FILES = ("netbank-export-*.csv", "statement-*.pdf", "truth.json")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="budgie", description="Budgie's command line.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="run the migrations on this profile's database")
    tagging = commands.add_parser("categorise", help="resolve imported transactions")
    tagging.add_argument("--live", action="store_true", help="enable live tagging and tracing")
    import_command = commands.add_parser(
        "import", help="import a bank file, or a folder of them, and print counts"
    )
    import_command.add_argument(
        "path", type=Path, help="a NetBank export, a statement PDF, or a folder holding them"
    )
    synth_command = commands.add_parser(
        "synth", help="write a synthetic export, statements and answer key"
    )
    synth_command.add_argument("--out", type=Path, required=True, help="the folder to write to")
    synth_command.add_argument(
        "--persona", choices=("weekly", "fortnightly", "monthly"), default="fortnightly"
    )
    synth_command.add_argument("--seed", type=int, default=1, help="the same seed, the same files")
    synth_command.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=synth.LAST_DAY,
        help=f"the day the files are downloaded, as YYYY-MM-DD (default {synth.LAST_DAY})",
    )
    serve = commands.add_parser("serve", help="start the web app on this machine")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true", help="restart when the code changes")
    serve.add_argument("--open", action="store_true", help="open the app in a browser")
    demo_command = commands.add_parser(
        "demo", help="load a synthetic person with a confirmed budget into an empty database"
    )
    demo_command.add_argument(
        "--persona", choices=("weekly", "fortnightly", "monthly"), default="fortnightly"
    )
    demo_command.add_argument(
        "--reset", action="store_true", help="empty the synthetic database first"
    )
    commands.add_parser("api-description", help="print the API description as JSON")
    args = parser.parse_args(argv)

    if args.command == "api-description":
        print(json.dumps(api.description(), indent=2))
        return 0

    try:
        settings = config.load()
        tagger = None
        if args.command == "categorise" and args.live:
            tagger = llm.Live(settings)
    except config.ConfigError as error:
        return _fail(str(error), status=2)

    if args.command == "serve":
        return _serve(args.port, reload=args.reload, open_browser=args.open)
    if args.command == "synth":
        return _synth(settings, args.out, args.seed, args.as_of, args.persona)
    try:
        engine = db.engine(settings.database_url.get_secret_value())
    except (ArgumentError, ValueError):
        return _fail("Invalid database configuration.", status=2)
    try:
        if args.command == "migrate":
            return _migrate(engine, settings)
        if args.command == "demo":
            return _demo(engine, settings, args.persona, reset=args.reset)
        with Session(engine) as session:
            if args.command == "categorise":
                with session.begin():
                    account_id = accounts.the_account(session)
                result = categorise.run(session, account_id, tagger)
                print(f"Pending: {result.pending}")
                print(f"Failed batches: {result.failed_batches}")
                return int(bool(result.failed_batches))
            return _import(session, settings, args.path)
    except OperationalError:
        return _fail(f"cannot reach the {settings.profile} database.")
    except ProgrammingError as error:
        if isinstance(error.orig, UndefinedTable):
            return _fail(
                f"the {settings.profile} database has no tables yet. Run the migrations first."
            )
        # A database from an earlier milestone has the old tables without the new columns.
        if isinstance(error.orig, UndefinedColumn):
            return _fail(
                f"the {settings.profile} database is behind the code. Run the migrations first."
            )
        return _fail("Database operation failed.")
    except SQLAlchemyError:
        return _fail("Database operation failed.")
    finally:
        engine.dispose()


def _synth(settings: config.Settings, out: Path, seed: int, as_of: date, persona: Rhythm) -> int:
    try:
        generated = synth.generate(seed, as_of, profile=settings.profile, persona=persona)
    except (synth.RealProfileRefused, ValueError) as error:
        return _fail(str(error), status=2)
    out.mkdir(parents=True, exist_ok=True)
    for pattern in _SYNTH_FILES:
        for old in out.glob(pattern):
            old.unlink()
    files = generated.files()
    for name, data in files.items():
        (out / name).write_bytes(data)
    print(f"Wrote {len(files)} synthetic files as of {_day(as_of)}: an export,")
    print(f"{len(generated.statements)} statements and the answer key, truth.json.")
    return 0


def _migrate(engine: Engine, settings: config.Settings) -> int:
    for name in db.migrate(engine):
        print(f"Ran {name}")
    print(f"The {settings.profile} database is up to date.")
    return 0


def _demo(engine: Engine, settings: config.Settings, persona: Rhythm, *, reset: bool) -> int:
    if settings.profile != "synthetic":
        return _fail("the demo only runs on the synthetic database.", status=2)
    if settings.database_url_real is not None:
        # By name alone: one server has many addresses, and a reset cannot be undone.
        real = db.engine(settings.database_url_real.get_secret_value())
        if db.name(engine) == db.name(real):
            return _fail(
                "the synthetic and real databases have the same name, so the demo will not run.",
                status=2,
            )
    if reset:
        with engine.begin() as connection:
            connection.execute(text("DROP SCHEMA public CASCADE"))
            connection.execute(text("CREATE SCHEMA public"))
        db.migrate(engine)
    # An invented name and address, which tagging needs before it accepts a payee.
    settings = settings.model_copy(
        update={
            "owner_name": SecretStr("Robin Example"),
            "owner_address": SecretStr("12 Sample Parade"),
        }
    )
    with Session(engine) as session:
        with session.begin():
            account_id = accounts.the_account(session)
            loaded = ledger.coverage(session, account_id, date.max).first is not None
        if loaded:
            print("The synthetic database already holds transactions, so it is left as it is.")
            print("Use `make demo RESET=1` to empty it and start again.")
            return 0
        try:
            demo.load(session, account_id, persona, config.today(settings), settings)
        except ValueError as error:
            return _fail(str(error), status=2)
    print(f"Loaded the {persona} person as of {_day(config.today(settings))}.")
    return 0


def _serve(port: int, *, reload: bool, open_browser: bool) -> int:
    if open_browser:
        threading.Thread(target=_open_when_ready, args=(port,), daemon=True).start()
    # A reload starts a new process, so the app is named here and builds itself.
    uvicorn.run(
        "budgie.api.main:create",
        factory=True,
        host="127.0.0.1",
        port=port,
        reload=reload,
        reload_dirs=[str(Path(__file__).parent)] if reload else None,
    )
    return 0


def _open_when_ready(port: int) -> None:
    address = f"http://localhost:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(address, timeout=1).close()
        except (urllib.error.URLError, OSError):
            time.sleep(0.1)
        else:
            webbrowser.open(address)
            return


def _import(session: Session, settings: config.Settings, path: Path) -> int:
    """Import a file, or every bank file in a folder: exports first, then statements.

    Prints counts only: never a transaction, never a file's name, which can carry
    an account number.
    """
    path = path.expanduser()
    if not path.is_dir():
        try:
            data = path.read_bytes()
        except OSError as error:
            return _fail(f"cannot read the file: {error.strerror}")
        return _import_one(session, settings, data)

    try:
        files = sorted(p for p in path.iterdir() if p.is_file() and not p.name.startswith("."))
        contents = [file.read_bytes() for file in files]
    except OSError as error:
        return _fail(f"cannot read a file in the folder: {error.strerror}")
    # Exports before statements, so a statement finds its rows stored. `import_file`
    # tells the two apart, and skips anything else as unrecognised.
    contents.sort(key=lambda data: data.startswith(b"%PDF"))

    imported = skipped = 0
    for number, data in enumerate(contents, start=1):
        print(f"File {number} of {len(contents)}:")
        status = _import_one(session, settings, data, skip_unrecognised=True)
        if status == _SKIPPED:
            skipped += 1
        elif status != 0:
            return status
        else:
            imported += 1
    if not imported:
        return _fail("the folder holds no NetBank export or statement PDF.")
    if skipped:
        print(f"Skipped {skipped} file(s) that are not a NetBank export or a statement PDF.")
    return 0


# What `_import_one` returns for a file it skipped.
_SKIPPED = -1


def _import_one(
    session: Session,
    settings: config.Settings,
    data: bytes,
    *,
    skip_unrecognised: bool = False,
) -> int:
    try:
        result = import_file(
            session,
            accounts.the_account(session),
            data,
            received_on=config.today(settings),
        )
    except UnrecognisedFile as error:
        session.rollback()
        if skip_unrecognised:
            print("Skipped: not a NetBank export or a statement PDF.")
            return _SKIPPED
        return _fail(str(error))
    except (InvalidFile, StatementRejected, PdftotextMissing) as error:
        session.rollback()
        return _fail(str(error))
    # Each file lands on its own, so a later file refused in a folder leaves this one stored.
    session.commit()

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


if __name__ == "__main__":
    sys.exit(main())
