"""Explicit entry points for the synthetic categorisation checks."""

import argparse
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Literal
from unittest.mock import patch
from uuid import uuid4

import psycopg
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from budgie import config, db, llm, testing

from . import mirror
from .baseline import Baseline, BaselineError
from .dataset import build
from .guard import Guard
from .harness import check
from .measure import ContractError, Report, compare, contract, measure, split_digest, versions
from .recordings import ReplayError, record, replay

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / ".eval-results"


@contextmanager
def _session(guard: Guard) -> Iterator[Session]:
    server = guard.settings.test_database_url.get_secret_value()
    with testing.temporary_database(server) as url:
        engine = db.engine(url)
        try:
            db.migrate(engine)
            with Session(engine) as session:
                yield session
        finally:
            engine.dispose()


def _execute(command: str, upload: bool, size: Literal[10, 25]) -> int:
    guard = Guard(config.load())
    data = build()
    state = Baseline(ROOT / ".baseline", ROOT / "evals/baselines/categorisation.json")
    held_out = ROOT / "evals/held_out.json"
    if command == "freeze" and held_out.exists():
        raise BaselineError("The freeze must precede the creation of held-out cases.")
    if command == "baseline" or (upload and held_out.exists()):
        if command == "baseline" or not state.report.exists():
            state.verify(versions(data))
        data = data.with_held_out(held_out)
        if state.report.exists():
            published = Report.model_validate_json(state.report.read_bytes())
            if published.split_digest != split_digest(data.held_out):
                raise BaselineError("Held-out cases differ from the published baseline.")
    if command == "sync":
        with mirror.connect() as client:
            mirror.sync(client, data)
        print("Verified the synthetic categorisation dataset.")
        return 0
    with _session(guard) as session:
        if command == "replay":
            print(f"Replayed {len(replay(session))} synthetic development cases.")
            return 0

        correct, planted = check(session, data, size)
        if command == "check":
            print(f"Scripted checks passed. Key {correct}, planted misses {correct - planted}.")
            return 0
        if upload:
            with mirror.connect() as client:
                mirror.verify(client, data)
        if command == "record":
            record(session, upload=upload)
            print("Recorded 40 synthetic development cases.")
            return 0
        if command == "contract":
            contract(session, guard, data, upload=upload)
            return 0

        version = versions(data, size)
        if command == "freeze":
            replay(session)
            state.freeze(version)
            print(version.model_dump_json(indent=2))
            return 0
        if command not in ("development", "baseline"):
            raise config.ConfigError("Unknown eval command.")

        model = llm.Live(guard.settings, upload=upload)
        if command == "baseline":
            state.reserve(version)
        directory = RESULTS / uuid4().hex
        report = measure(
            session,
            data.held_out if command == "baseline" else data.development,
            model,
            version,
            split="held-out" if command == "baseline" else "development",
            directory=directory,
        )
        print(report.model_dump_json(indent=2))
        if not report.complete:
            return 1
        if command == "baseline":
            state.publish(report)
        if upload:
            with mirror.connect() as client:
                name = mirror.experiment(client, data, report, directory)
            print(f"Uploaded experiment {name}", file=sys.stderr)
        return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals", allow_abbrev=False)
    parser.add_argument(
        "command",
        choices=(
            "compare",
            "sync",
            "check",
            "replay",
            "development",
            "record",
            "contract",
            "freeze",
            "baseline",
        ),
    )
    parser.add_argument("reports", type=Path, nargs="*")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--upload", action="store_true")
    parser.add_argument("--confirm-held-out", action="store_true")
    parser.add_argument("--call-size", type=int, choices=(10, 25), default=10)
    args = parser.parse_args(argv)
    try:
        Guard(config.load())
        if args.call_size != 10 and args.command not in ("development", "check"):
            raise config.ConfigError("Only development checks can change the call size.")
        if args.command == "sync" and not args.upload:
            raise config.ConfigError("Dataset sync requires --upload.")
        live = args.command not in ("compare", "sync", "check", "replay", "freeze")
        if args.live != live or (args.upload and not live and args.command != "sync"):
            raise config.ConfigError(
                "Use --live only for development, record, contract or baseline."
            )
        if (args.command == "baseline") != args.confirm_held_out:
            raise config.ConfigError("Only the final baseline requires --confirm-held-out.")
        if args.command == "compare":
            if len(args.reports) != 2:
                raise config.ConfigError("Compare needs a reference and candidate report.")
            reference, candidate = (
                Report.model_validate_json(p.read_bytes()) for p in args.reports
            )
            print(compare(reference, candidate).model_dump_json(indent=2))
            return 0
        if args.reports:
            raise config.ConfigError("Only compare accepts report files.")
        # The application reads identity checks from the process environment.
        identity = {
            "BUDGIE_OWNER_NAME": "Robin Example",
            "BUDGIE_OWNER_ADDRESS": "12 Sample Parade",
        }
        with patch.dict("os.environ", identity):
            return _execute(args.command, args.upload, args.call_size)
    except config.ConfigError as error:
        print(error, file=sys.stderr)
        return 2
    except (BaselineError, ContractError, ReplayError, mirror.MirrorError) as error:
        print(error, file=sys.stderr)
        return 1
    except (psycopg.Error, SQLAlchemyError, OSError, RuntimeError, ValueError):
        print("Synthetic check failed. Check the test database and frozen inputs.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
