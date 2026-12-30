"""How saving is going, and how long an amount would take (decision 172)."""

from datetime import date

from sqlalchemy.orm import Session

from budgie import cycles, ledger
from budgie.cycles.calendar import DAY
from budgie.model import Model

from .store import plan

_RECENT = 3
# Past this, a date says nothing useful.
_LONGEST = 100 * 366


class Past(Model):
    """What one finished cycle saved, against its own target."""

    start: date
    end: date
    saved: int
    target: int


class Reach(Model):
    """`done_by` is the last day of the cycle that gets there, or None past a lifetime."""

    cycles: int
    start: date
    done_by: date | None


def recent(session: Session, account_id: int, as_of: date) -> tuple[Past, ...]:
    """The last few finished cycles since the first budget, oldest first. One with rows
    missing is left out, because a transfer to savings could be among them."""
    gaps = ledger.coverage(session, account_id, as_of).gaps
    whole = [
        cycle
        for cycle in cycles.since_first(session, account_id, as_of)
        if cycle.end - DAY <= as_of
        and not any(g.before >= cycle.start and g.after < cycle.end for g in gaps)
    ]
    found = []
    for cycle in whole[-_RECENT:]:
        totals = ledger.category_totals(session, account_id, cycle.start, cycle.end)
        current = plan(session, account_id, cycle.start)
        assert current
        found.append(
            Past(
                start=cycle.start,
                end=cycle.end,
                saved=-totals.get("savings", 0),
                target=current.target,
            )
        )
    return tuple(found)


def reach(session: Session, account_id: int, as_of: date, cents: int, rate: int) -> Reach:
    """How many cycles saving `rate` cents in each takes, starting with the next one."""
    if cents <= 0 or rate <= 0:
        raise ValueError("Both the amount and the rate must be more than nothing")
    current = cycles.at(session, account_id, as_of)
    count = -(-cents // rate)
    following = cycles.at(session, account_id, current.end)
    days = (following.end - following.start).days
    done_by = None
    if count * days <= _LONGEST:
        done_by = following.settings.schedule().shift(following.start, count) - DAY
    return Reach(cycles=count, start=following.start, done_by=done_by)
