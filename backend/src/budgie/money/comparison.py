"""Fixed charges fall due on their own dates. Reserve set-asides accumulate."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from budgie import ledger, recurring
from budgie.cycles.calendar import DAY
from budgie.model import Model

from .store import plan
from .tables import Goal


class Comparison(Model):
    as_of: date
    start: date
    planned: int
    actual: int
    missing: int = 0
    changed: int = 0
    extra: int = 0


def compare(session: Session, account_id: int, as_of: date) -> dict[str, Comparison]:
    current = plan(session, account_id, as_of)
    if not current:
        raise ValueError("No confirmed plan")
    cycle = current.cycle
    first = session.scalar(select(func.min(Goal.effective)).where(Goal.account_id == account_id))
    assert first
    year = max(as_of.replace(month=1, day=1), first)
    reserves = {k: 0 for k, kind in current.kinds.items() if kind == "reserve"}
    day = year
    while reserves and day <= as_of:
        period = plan(session, account_id, day)
        assert period
        for slug in reserves:
            if period.kinds.get(slug) == "reserve":
                reserves[slug] += period.amounts[slug]
        day = period.cycle.end
    items = recurring.detect(session, account_id, as_of).items
    rows = ledger.movements(
        session, account_id, start=min(year, cycle.start - DAY * 4), through=as_of
    )
    by_id = {r.id: r for r in rows}
    result = {}
    for slug, kind in current.kinds.items():
        start = year if kind == "reserve" else cycle.start
        posted = [
            r
            for r in rows
            if r.posted_date >= start and r.category and current.categories.get(r.category) == slug
        ]
        actual = -sum(r.amount_cents for r in posted)
        planned = reserves.get(slug, current.amounts[slug])
        changed = missing = extra = 0
        if kind == "fixed":
            planned = 0
            matched: set[int] = set()
            for item in items:
                if (
                    not item.confirmed
                    or not item.category
                    or current.categories.get(item.category) != slug
                ):
                    continue
                for due in item.dates(start, cycle.end):
                    planned += item.amount
                    missing += int(due in item.missed)
                    key = item.matches.get(due)
                    if key in by_id and key is not None:
                        changed += int(-by_id[key].amount_cents != item.amount)
                matched.update(item.matches.values())
            extra = sum(r.amount_cents < 0 and r.id not in matched for r in posted)
        result[slug] = Comparison(
            as_of=as_of,
            start=start,
            planned=planned,
            actual=actual,
            missing=missing,
            changed=changed,
            extra=extra,
        )
    return result
