"""Received income and the share released to each cycle (decisions 117–118)."""

from collections import Counter
from datetime import date
from typing import Literal

from sqlalchemy.orm import Session

from budgie import ledger, recurring
from budgie.cycles.calendar import DAY, PER_YEAR
from budgie.model import Model

from .cash import Projection, project
from .comparison import Comparison, comparisons
from .models import Plan
from .pay import MONTHLY_PAYMENTS, portion
from .store import plan


class Share(Model):
    primary: bool
    received: date
    cents: int
    start: date
    end: date
    available: int


class Allowance(Model):
    since: date
    shares: tuple[Share, ...]
    available: int
    extra_pay: int
    carry: int
    target: int
    fixed: int
    reserve: int
    spent: int
    remaining: int


Missing = Literal["plan", "gap", "payday", "closing_balance"]


class Overview(Model):
    as_of: date
    last_posted: date | None
    gaps: tuple[ledger.Gap, ...] = ()
    start: date | None = None
    end: date | None = None
    missing: tuple[Missing, ...] = ()
    next_payday: date | None = None
    lines: dict[str, Comparison] = {}
    other_income: int | None = None
    income: int | None = None
    saved: int | None = None
    target: int | None = None
    projection: Projection | None = None
    extra_pay: int | None = None
    safe_to_spend: Allowance | None = None


def _shares(
    session: Session,
    account_id: int,
    current: Plan,
    rows: list[ledger.Movement],
    payers: dict[int, recurring.Item],
) -> tuple[list[Share], int]:
    cycle = current.cycle
    shares = []
    counts: Counter[int] = Counter()
    extra = 0
    for row in rows:
        payer = payers.get(row.merchant_id or -1)
        if not payer or row.category != "income" or row.amount_cents <= 0:
            continue
        primary = payer.merchant_id == cycle.settings.primary
        received = row.posted_date
        if received >= cycle.end:
            continue
        due = payer.shift(payer.containing(received), 1)
        if payer.matches.get(due) == row.id:
            due = payer.shift(due, 1)
        if received < cycle.start and due <= cycle.start:
            continue
        # A change of budget rhythm cannot reallocate an earlier receipt.
        original = plan(session, account_id, received) if received < current.effective else current
        rhythm = (original or current).cycle.settings.rhythm
        if PER_YEAR[rhythm] <= PER_YEAR[payer.rhythm]:
            if not cycle.start <= received < cycle.end:
                continue
            count = (
                MONTHLY_PAYMENTS[payer.rhythm]
                if rhythm == "monthly"
                else PER_YEAR[payer.rhythm] // PER_YEAR[rhythm]
            )
            counts[payer.merchant_id] += 1
            if counts[payer.merchant_id] > count:
                extra += row.amount_cents
                continue
            shares.append(
                Share(
                    primary=primary,
                    received=received,
                    cents=row.amount_cents,
                    start=received,
                    end=cycle.end,
                    available=row.amount_cents,
                )
            )
            continue
        start = max(received, cycle.start)
        end = min(due, cycle.end)
        if start >= end:
            continue
        cents = portion(row.amount_cents, received, due, start, end)
        shares.append(
            Share(
                primary=primary,
                received=received,
                cents=row.amount_cents,
                start=start,
                end=end,
                available=cents,
            )
        )
    return shares, extra


def _allowance(
    session: Session,
    account_id: int,
    current: Plan,
    rows: list[ledger.Movement],
    payers: dict[int, recurring.Item],
    as_of: date,
    totals: dict[str, int],
) -> Allowance:
    cycle = current.cycle
    shares, extra = _shares(session, account_id, current, rows, payers)
    since = cycle.start
    carry = 0
    # The receipt cycle keeps all its own terms, but a new payday ends
    # the previous cheque's carry, including when it falls mid-cycle.
    primary = [s for s in shares if s.primary]
    if primary and all(s.received < cycle.start and s.end > as_of for s in primary):
        previous = plan(session, account_id, cycle.start - DAY)
        if previous:
            prior = _allowance(
                session,
                account_id,
                previous,
                rows,
                payers,
                cycle.start - DAY,
                ledger.category_totals(session, account_id, previous.cycle.start, cycle.start),
            )
            since, carry = prior.since, prior.remaining
    available = sum(s.available for s in shares)
    fixed = sum(line.amount for line in current.lines.values() if line.kind == "fixed")
    reserve = sum(line.amount for line in current.lines.values() if line.kind == "reserve")
    flexible = {
        c for line in current.lines.values() if line.kind == "flexible" for c in line.categories
    }
    spent = -sum(totals.get(c, 0) for c in flexible)
    return Allowance(
        since=since,
        shares=tuple(shares),
        extra_pay=extra,
        available=available,
        carry=carry,
        fixed=fixed,
        reserve=reserve,
        target=current.target,
        spent=spent,
        remaining=available + carry - current.target - fixed - reserve - spent,
    )


def overview(session: Session, account_id: int, as_of: date) -> Overview:
    current = plan(session, account_id, as_of)
    report = recurring.detect(session, account_id, as_of)
    if not current:
        return Overview(
            as_of=as_of, last_posted=report.last_posted, gaps=report.gaps, missing=("plan",)
        )
    payers = {
        i.merchant_id: i
        for i in report.items
        if i.confirmed and not i.needs_review and i.kind == "income"
    }
    primary = payers.get(current.cycle.settings.primary or -1)
    cycle = current.cycle
    # A monthly receipt can fund several short cycles. Include the prior
    # receipt cycle and its overlap, even with early posting.
    rows = ledger.movements(session, account_id, start=cycle.start - DAY * 70, through=as_of)
    totals = ledger.category_totals(session, account_id, cycle.start, as_of + DAY)
    income = ledger.confirmed_income(
        session, account_id, current.cycle.start, as_of + DAY, set(payers)
    )
    safe = _allowance(session, account_id, current, rows, payers, as_of, totals)
    saved = -totals.get("savings", 0)
    payday = primary.shift(primary.containing(as_of), 1) if primary else None
    if primary and payday and payday in primary.matches:
        payday = primary.shift(payday, 1)
    lines = comparisons(session, account_id, current, report, totals)
    gaps = tuple(g for g in report.gaps if g.before >= safe.since)
    missing: list[Missing] = ["gap"] if gaps else []
    if not payday:
        missing.append("payday")
    if report.coverage.closing is None:
        missing.append("closing_balance")
    return Overview(
        as_of=as_of,
        next_payday=payday,
        last_posted=report.last_posted,
        gaps=gaps,
        missing=tuple(missing),
        lines=lines,
        income=income.total,
        start=cycle.start,
        end=cycle.end,
        other_income=income.other,
        saved=saved,
        target=current.target,
        projection=None
        if gaps or not payday
        else project(session, account_id, current, report, payday, saved, lines, safe.carry),
        safe_to_spend=None if gaps or not payday else safe,
        extra_pay=safe.extra_pay,
    )
