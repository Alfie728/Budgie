"""Fixed charges fall due on their own dates. Reserve set-asides accumulate."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from budgie import ledger, recurring
from budgie.cycles.calendar import DAY
from budgie.model import Model

from .models import Plan
from .store import plan
from .tables import Goal


class Comparison(Model):
    as_of: date
    start: date
    planned: int | None
    actual: int
    difference: int | None
    complete: bool
    last_posted: date | None
    gaps: tuple[ledger.Gap, ...]
    missing: int | None = 0
    changed: int = 0
    extra: int = 0


def compare(session: Session, account_id: int, as_of: date) -> dict[str, Comparison]:
    current = plan(session, account_id, as_of)
    if not current:
        raise ValueError("No confirmed plan")
    totals = ledger.category_totals(session, account_id, current.cycle.start, as_of + DAY)
    report = recurring.detect(session, account_id, as_of)
    return comparisons(session, account_id, current, report, totals)


def comparisons(
    session: Session,
    account_id: int,
    current: Plan,
    report: recurring.Detection,
    cycle_totals: dict[str, int],
) -> dict[str, Comparison]:
    as_of = report.as_of
    cycle = current.cycle
    first = session.scalar(select(func.min(Goal.effective)).where(Goal.account_id == account_id))
    assert first
    year = max(as_of.replace(month=1, day=1), first)
    categories = current.categories
    reserves: dict[str, int | None] = {
        k: 0 for k, line in current.lines.items() if line.kind == "reserve"
    }
    day = year
    while reserves and day <= as_of:
        period = plan(session, account_id, day)
        assert period
        for line in period.lines.values():
            if line.kind != "reserve":
                continue
            # Follow the categories through renames and merges. A historical lump sum
            # cannot be apportioned after a split without further information.
            destinations = {categories[c] for c in line.categories}
            for slug in destinations & reserves.keys():
                previous = reserves[slug]
                reserves[slug] = (
                    previous + line.amount
                    if len(destinations) == 1 and previous is not None
                    else None
                )
        day = period.cycle.end
    totals = {cycle.start: cycle_totals}
    if reserves and year != cycle.start:
        totals[year] = ledger.category_totals(session, account_id, year, as_of + DAY)
    rows = ledger.movements(session, account_id, start=cycle.start - DAY * 4, through=as_of)
    by_id = {r.id: r for r in rows}
    result = {}
    for slug, approved in current.lines.items():
        kind = approved.kind
        start = year if kind == "reserve" else cycle.start
        posted = [
            r
            for r in rows
            if r.posted_date >= start and r.category and categories.get(r.category) == slug
        ]
        actual = -sum(totals[start].get(c, 0) for c in approved.categories)
        planned = reserves.get(slug, approved.amount)
        complete = planned is not None and report.coverage.covers(start, as_of + DAY)
        changed = missing = extra = 0
        if kind == "fixed":
            planned = 0
            matched: set[int] = set()
            for item in report.items:
                if (
                    not item.confirmed
                    or item.needs_review
                    or not item.category
                    or categories.get(item.category) != slug
                ):
                    continue
                for due in item.dates(start, cycle.end):
                    planned += item.amount
                    if due in item.unverified:
                        complete = False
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
            difference=planned - actual if planned is not None else None,
            complete=complete,
            gaps=tuple(g for g in report.gaps if g.before >= start and g.after <= as_of),
            last_posted=report.last_posted,
            missing=missing if complete else None,
            changed=changed,
            extra=extra,
        )
    return result
