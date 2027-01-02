"""The commands for the 20 questions. Nothing is sent without --live."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Literal
from uuid import uuid4

import psycopg
from sqlalchemy.exc import SQLAlchemyError

from budgie import config, llm

from ..shared.archive import ReplayError
from ..shared.guard import Guard
from ..shared.trials import ROOT, TRIALS
from ..shared.upload import MirrorError, connect
from . import mirror, recordings, report
from .cases import CASES, by_id
from .check import check
from .judge import Judge
from .review import review
from .world import claude, world

RESULTS = ROOT / ".eval-results/questions"


def _latest() -> Path:
    runs = sorted(RESULTS.glob(f"*/{report.REPORT}"), key=lambda path: path.stat().st_mtime)
    if not runs:
        raise config.ConfigError("There is no finished run yet.")
    return runs[-1].parent


def _run(
    guard: Guard,
    effort: Literal["low", "medium"] | None,
    trials: int,
    only: Sequence[str],
    live: bool,
    upload: bool,
) -> int:
    job = llm.CHAT.model_copy(update={"effort": effort}) if effort else llm.CHAT
    cases = [by_id(case_id) for case_id in dict.fromkeys(only)] or list(CASES)
    answers = trials * len(cases)
    print(
        f"{answers} answers from {job.model} at {job.effort} effort, and up to {answers} "
        f"calls to the judge, {llm.ANSWER_JUDGE.model}."
    )
    if not live:
        print("Nothing was sent. Add --live to run it.")
        return 0
    # Opened first, so that a missing key or a stale dataset costs nothing.
    model, judge = claude(guard, job), Judge(guard)
    if upload:
        with connect() as client:
            mirror.verify(client)
    directory = RESULTS / uuid4().hex
    with world(guard) as place:
        check(place)
        found = report.run(
            place, model, job, directory, judging=judge.opinion, trials=trials, cases=cases
        )
    print(report.describe(found))
    print(f"Saved in {directory}")
    if trials < TRIALS:
        print(f"{trials} trial is for developing. Only {TRIALS} can pass.")
    if upload:
        with connect() as client:
            name = mirror.experiment(client, found, report.load_rows(directory), directory.name)
        print(f"Uploaded experiment {name}")
    return 0 if found.passed else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.questions", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="Test the scorer, with no model")
    commands.add_parser("replay", help="Replay the recorded answers, with no key")
    asking = commands.add_parser("run", help="Ask Claude the questions. Paid, so it needs --live")
    asking.add_argument("--live", action="store_true")
    asking.add_argument("--upload", action="store_true")
    asking.add_argument("--effort", choices=("low", "medium"))
    asking.add_argument("--trials", type=int, choices=(1, TRIALS), default=TRIALS)
    asking.add_argument("--only", nargs="+", default=[], choices=[case.id for case in CASES])
    for name, text in (
        ("keep", "Make a finished run the recording"),
        ("review", "Agree or disagree with the judge"),
        ("summary", "Show a finished run as markdown"),
    ):
        commands.add_parser(name, help=text).add_argument("run", type=Path, nargs="?")
    comparing = commands.add_parser("compare", help="Compare a later run with an earlier one")
    comparing.add_argument("runs", type=Path, nargs=2)
    commands.add_parser("sync", help="Copy the questions to LangSmith").add_argument(
        "--upload", action="store_true"
    )
    args = parser.parse_args(argv)
    try:
        guard = Guard(config.load())
        match args.command:
            case "check":
                with world(guard) as place:
                    right, planted = check(place)
                print(f"{right} right answers passed and {planted} planted mistakes were caught.")
            case "replay":
                with world(guard) as place:
                    current = recordings.replay(place)
                print(f"Replayed {len(CASES)} recorded answers.")
                if not current:
                    print("They were recorded with older instructions. Only a live run tests new.")
            case "run":
                if args.upload and not args.live:
                    raise config.ConfigError("--upload needs --live.")
                return _run(guard, args.effort, args.trials, args.only, args.live, args.upload)
            case "keep":
                archive = recordings.keep(args.run or _latest())
                passed = sum(kept.passed for kept in archive.cases)
                print(f"Kept {len(archive.cases)} answers, of which {passed} passed.")
            case "review":
                folder = args.run or _latest()
                print(f"Saved {review(report.load_rows(folder), folder.name)} labels.")
            case "summary":
                folder = args.run or _latest()
                found = report.load(folder / report.REPORT)
                print(report.summary(found, report.load_rows(folder)))
            case "compare":
                old, new = (report.load(folder / report.REPORT) for folder in args.runs)
                print(report.compare(old, new).model_dump_json(indent=2))
            case "sync":
                if not args.upload:
                    raise config.ConfigError("Dataset sync requires --upload.")
                with connect() as client:
                    mirror.sync(client)
                print("Verified the questions dataset.")
        return 0
    except config.ConfigError as error:
        print(error, file=sys.stderr)
        return 2
    except (ReplayError, MirrorError) as error:
        print(error, file=sys.stderr)
        return 1
    except (psycopg.Error, SQLAlchemyError):
        print("The questions could not run. Check the test database.", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ValueError) as error:
        # These can only quote made-up people, because the guard has already run.
        print(f"The questions could not run: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
