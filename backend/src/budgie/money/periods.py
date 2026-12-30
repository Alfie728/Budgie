"""Finding a period by a day in it: a budget cycle, or an earlier one worked out for display.

The pages and the chat's lookups both use this, so they agree on every date.
"""

from datetime import date

from sqlalchemy.orm import Session

from budgie import cycles, ledger
from budgie.cycles.calendar import DAY

from .earlier import Basis, Period, earlier


class UnknownPeriod(ValueError):
    """The day is in the future, or before Budgie's data starts."""


class Found(Period):
    """A period and how fresh its figures are. `end` is exclusive.

    `through` is the last day the figures include: the as-of date, or the
    period's own last day when that came first. It is None when the data stops
    before the period starts.
    """

    # What the dates are counted from before the first budget, and None from then on.
    basis: Basis | None
    # The day the history starts, when that is partway through the period.
    data_from: date | None
    current: bool
    as_of: date | None
    newest: date | None
    through: date | None
    previous: date | None
    gaps: tuple[ledger.Gap, ...]


def find(session: Session, account_id: int, day: date, today: date) -> Found:
    """The period containing `day`."""
    if day > today:
        raise UnknownPeriod
    as_of = ledger.as_of(session, account_id, today)
    known = ledger.coverage(session, account_id, as_of or today)
    budgeted = cycles.since_first(session, account_id, today)
    first = budgeted[0] if budgeted else None
    before = None
    if first and day >= first.start:
        found: cycles.Cycle | Period = cycles.at(session, account_id, day)
    else:
        before = earlier(session, account_id, as_of or today, first)
        found = before.containing(day)
    if known.first and found.end <= known.first:
        raise UnknownPeriod
    previous = None
    if known.first and known.first < found.start:
        # The cycle before the first budget is counted back like the rest.
        if first and found.start > first.start:
            previous = cycles.at(session, account_id, found.start - DAY).start
        else:
            counted = before or earlier(session, account_id, as_of or today, first)
            previous = counted.containing(found.start - DAY).start
    return Found(
        start=found.start,
        end=found.end,
        current=found.end > today,
        basis=before.basis if before else None,
        data_from=known.first if known.first and known.first > found.start else None,
        as_of=as_of,
        newest=known.last,
        through=min(as_of, found.end - DAY) if as_of and as_of >= found.start else None,
        previous=previous,
        gaps=tuple(g for g in known.gaps if g.before >= found.start and g.after < found.end),
    )
