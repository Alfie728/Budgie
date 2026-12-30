"""How saving is going, and how long an amount would take (decision 172)."""

from datetime import date
from fractions import Fraction

from sqlalchemy.orm import Session

from budgie import cycles, ledger
from budgie.cycles.calendar import DAY, PER_YEAR, Rhythm
from budgie.model import Model

from .store import plan

_RECENT = 3
# A date further off than this says nothing useful.
LONGEST_YEARS = 100


class FinishedCycle(Model):
    """What one finished cycle saved. `saved` is None when some of its rows are missing."""

    cycle: cycles.Cycle
    saved: int | None
    target: int


class TimeToSave(Model):
    """`cycles` is counted from `start`, and `done_by` is the last day of the last one.

    `done_by` is None when it would take over `LONGEST_YEARS`.
    """

    cycles: int
    rhythm: Rhythm
    start: date
    done_by: date | None


def saved(session: Session, account_id: int, start: date, through: date) -> int:
    return -ledger.category_totals(session, account_id, start, through + DAY).get("savings", 0)


def finished(
    session: Session, account_id: int, as_of: date | None, today: date
) -> tuple[FinishedCycle, ...]:
    """The last few cycles to end since the first budget, oldest first."""
    ended = [c for c in cycles.since_first(session, account_id, today) if c.end <= today]
    gaps = ledger.coverage(session, account_id, as_of).gaps if as_of else ()
    found = []
    for cycle in ended[-_RECENT:]:
        last = cycle.end - DAY
        whole = (
            as_of is not None
            and last <= as_of
            and not any(g.before >= cycle.start and g.after <= last for g in gaps)
        )
        current = plan(session, account_id, cycle.start)
        assert current
        found.append(
            FinishedCycle(
                cycle=cycle,
                saved=saved(session, account_id, cycle.start, last) if whole else None,
                target=current.target,
            )
        )
    return tuple(found)


def _coming(session: Session, account_id: int, today: date) -> tuple[cycles.Cycle, cycles.Cycle]:
    """The next cycle, and the one after. A change of pay rhythm can cut the next one short,
    so only the one after shows what a full cycle is like from then on."""
    following = cycles.at(session, account_id, cycles.at(session, account_id, today).end)
    return following, cycles.at(session, account_id, following.end)


def target_rate(session: Session, account_id: int, today: date) -> Fraction:
    """The target for each full cycle to come."""
    _, full = _coming(session, account_id, today)
    current = plan(session, account_id, full.start)
    assert current
    return Fraction(current.target)


def average_rate(
    session: Session, account_id: int, today: date, past: tuple[FinishedCycle, ...]
) -> Fraction | None:
    """What was really saved lately, for each full cycle to come. None with nothing to go by.

    A fortnight's saving counts as two weeks' worth once pay turns weekly.
    """
    known = [(each.cycle, each.saved) for each in past if each.saved is not None]
    if not known:
        return None
    _, full = _coming(session, account_id, today)
    coming = PER_YEAR[full.settings.rhythm]
    parts = [c.part * Fraction(coming, PER_YEAR[c.settings.rhythm]) for c, _ in known]
    return sum(cents for _, cents in known) / sum(parts, Fraction(0))


def time_to_save(
    session: Session, account_id: int, today: date, cents: int, rate: Fraction
) -> TimeToSave:
    """How long an amount takes when each full cycle from the next one on saves `rate` cents."""
    if cents <= 0 or rate <= 0:
        raise ValueError("Both the amount and the rate must be more than nothing")
    following, full = _coming(session, account_id, today)
    after = -(-max(Fraction(0), cents - rate * following.part) // rate)
    rhythm = full.settings.rhythm
    return TimeToSave(
        cycles=1 + after,
        rhythm=rhythm,
        start=following.start,
        done_by=full.settings.schedule().shift(full.start, after) - DAY
        if after < LONGEST_YEARS * PER_YEAR[rhythm]
        else None,
    )
