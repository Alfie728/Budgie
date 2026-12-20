"""The synthetic generator: made-up bank files for three personas.

`generate` derives the export, statements and answer key from one invented
history (decision 69). `setup` supplies answers independently (decision 120).
"""

import json
import random
from datetime import date, timedelta

from budgie.config import Profile
from budgie.cycles.calendar import Rhythm
from budgie.model import Model
from budgie.synth import households
from budgie.synth import persona as friday
from budgie.synth.export import export_csv
from budgie.synth.history import HistoryRow, TrueEvent, with_balances
from budgie.synth.setup import setup
from budgie.synth.statement import statement_pdf

# The persona's two years. The last day is the default as-of date.
FIRST_DAY, LAST_DAY = friday.START, friday.END

# The persona's first statement number. Any number would do.
_FIRST_STATEMENT = 31


class RealProfileRefused(Exception):
    """The generator was asked to run on the real profile."""

    def __init__(self) -> None:
        super().__init__(
            "The synthetic generator does not run on the real profile,"
            " so invented rows never mix with real ones."
        )


class Statement(Model):
    """One month's statement, for the rows posted in the month that starts on `start`."""

    start: date
    pdf: bytes


class Generated(Model):
    as_of: date
    export: bytes
    statements: list[Statement]
    answer_key: list[TrueEvent]

    def files(self) -> dict[str, bytes]:
        """Each file by the name it is written under."""
        return {
            f"netbank-export-{self.as_of.isoformat()}.csv": self.export,
            **{f"statement-{s.start:%Y-%m}.pdf": s.pdf for s in self.statements},
            "truth.json": _answer_key_json(self),
        }


def generate(
    seed: int, as_of: date = LAST_DAY, *, profile: Profile, persona: Rhythm = "fortnightly"
) -> Generated:
    """The files a user would have on the as-of date. The same seed gives the same bytes.

    `profile` is the profile the caller runs on. The generator refuses the real one,
    and an as-of date outside the persona's two years (decision 80).
    """
    if profile != "synthetic":
        raise RealProfileRefused()
    if not FIRST_DAY <= as_of <= LAST_DAY:
        raise ValueError(
            f"The as-of date must fall in the persona's two years,"
            f" {_long_date(FIRST_DAY)} to {_long_date(LAST_DAY)}."
        )
    planners = {
        "fortnightly": friday.plan,
        "weekly": households.weekly,
        "monthly": households.monthly,
    }
    if persona not in planners:
        raise ValueError("Unknown synthetic persona")
    history = with_balances(planners[persona](random.Random(seed)), friday.OPENING_CENTS)
    rows = [row for row in history if row.event.posted_date <= as_of]
    return Generated(
        as_of=as_of,
        export=export_csv(rows),
        statements=_monthly_statements(rows, as_of),
        answer_key=[row.event for row in rows],
    )


def _monthly_statements(rows: list[HistoryRow], as_of: date) -> list[Statement]:
    """A statement for each calendar month of posted rows that is over by the as-of date."""
    statements: list[Statement] = []
    opening = friday.OPENING_CENTS
    start = friday.START
    while True:
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        if end > as_of:
            return statements
        month = [row for row in rows if start <= row.event.posted_date <= end]
        pdf = statement_pdf(_FIRST_STATEMENT + len(statements), start, end, opening, month)
        statements.append(Statement(start=start, pdf=pdf))
        opening = month[-1].balance_cents if month else opening
        start = end + timedelta(days=1)


def _long_date(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


def _answer_key_json(generated: Generated) -> bytes:
    events = [event.model_dump(mode="json") for event in generated.answer_key]
    document = {"as_of": generated.as_of.isoformat(), "events": events}
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode()


__all__ = [
    "FIRST_DAY",
    "LAST_DAY",
    "Generated",
    "RealProfileRefused",
    "Statement",
    "TrueEvent",
    "generate",
    "setup",
]
