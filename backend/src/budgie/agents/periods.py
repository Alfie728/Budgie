"""The dates a lookup covers. "Current" always means the cycle containing today."""

from datetime import date

from langchain_core.tools import ToolException
from sqlalchemy.orm import Session

from budgie import ledger, money
from budgie.model import Model


def day(value: date) -> str:
    """A date as people say it: 4 December 2026."""
    return f"{value.day} {value:%B %Y}"


def days(first: date, last: date) -> str:
    """Two dates as people say them: 20 November to 3 December 2026."""
    if first == last:
        return day(first)
    if (first.year, first.month) == (last.year, last.month):
        return f"{first.day} to {day(last)}"
    if first.year == last.year:
        return f"{first.day} {first:%B} to {day(last)}"
    return f"{day(first)} to {day(last)}"


class Range(Model):
    """Inclusive dates. `last` is never later than the data, and None when there is none."""

    first: date
    last: date | None
    as_of: date | None
    missing: tuple[str, ...]


def cycle(session: Session, account: int, period: str, today: date) -> money.Found:
    """`current`, `previous` or any date inside the cycle."""
    current = money.find(session, account, today, today)
    if period == "current":
        return current
    if period == "previous":
        if current.previous is None:
            raise ToolException("There is no data from before the current cycle.")
        return money.find(session, account, current.previous, today)
    try:
        wanted = date.fromisoformat(period)
    except ValueError:
        raise ToolException(
            'The period must be "current", "previous" or a date as YYYY-MM-DD.'
        ) from None
    try:
        return money.find(session, account, wanted, today)
    except money.UnknownPeriod:
        raise ToolException(
            f"{day(wanted)} is in the future, or before Budgie's data starts."
        ) from None


def resolve(
    session: Session,
    account: int,
    today: date,
    period: str,
    date_from: date | None,
    date_to: date | None,
) -> Range:
    """The dates asked for, cut to what Budgie has, with a note on anything cut or missing."""
    as_of = ledger.as_of(session, account, today)
    known = ledger.coverage(session, account, as_of or today)
    if as_of is None or known.first is None:
        return Range(
            first=today, last=None, as_of=as_of, missing=("Budgie has no transactions yet.",)
        )
    if date_from or date_to:
        first, last = date_from or known.first, date_to or today
        if first > last:
            raise ToolException("date_from is later than date_to.")
    elif period == "all":
        first, last = known.first, as_of
    else:
        found = cycle(session, account, period, today)
        first, last = found.start, found.through or found.start
    missing = []
    if as_of < first or last < known.first:
        missing.append(
            f"Budgie only has transactions from {day(known.first)}, last updated {day(as_of)}."
        )
        return Range(first=first, last=None, as_of=as_of, missing=tuple(missing))
    if first < known.first:
        missing.append(f"Budgie's data starts on {day(known.first)}.")
        first = known.first
    last = min(last, as_of)
    return Range(
        first=first, last=last, as_of=as_of, missing=(*missing, *gaps(known.gaps, first, last))
    )


def gaps(found: tuple[ledger.Gap, ...], first: date, last: date) -> list[str]:
    """What to say about dates with rows missing."""
    return [
        f"Some transactions between {day(gap.after)} and {day(gap.before)} are missing, "
        "so these figures may be wrong."
        for gap in found
        if gap.before >= first and gap.after <= last
    ]
