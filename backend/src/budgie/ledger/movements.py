"""Posted movements, including the original evidence from both bank files."""

from datetime import date
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from budgie.model import Model

from .banks import commbank_id
from .chain import Gap, trace
from .tables import Import, Transaction


class Resolution(Model):
    override: bool
    merchant_id: int | None
    merchant: str | None
    location: str | None
    memo: str | None
    category: str | None
    source: Literal["user", "rule", "merchant", "model"] | None


class Movement(Resolution):
    id: int
    posted_date: date
    amount_cents: int
    description: str
    raw_description: str | None


def movements(
    session: Session, account_id: int, *, start: date = date.min, through: date = date.max
) -> list[Movement]:
    rows = session.scalars(
        select(Transaction)
        .where(
            Transaction.account_id == account_id, Transaction.posted_date.between(start, through)
        )
        .order_by(Transaction.posted_date, Transaction.id.desc())
    )
    return [Movement.model_validate(row, from_attributes=True) for row in rows]


def apply_resolutions(session: Session, account_id: int, changes: dict[int, Resolution]) -> None:
    if not changes:
        return
    saved = session.scalars(
        select(Transaction).where(Transaction.account_id == account_id, Transaction.id.in_(changes))
    )
    rows = {row.id: row for row in saved}
    if rows.keys() != changes.keys():
        raise ValueError("Unknown transaction for this account")
    for key, change in changes.items():
        row = rows[key]
        row.merchant_id = change.merchant_id
        row.merchant = change.merchant
        row.override = change.override
        row.memo = change.memo
        row.location = change.location
        row.category = change.category
        row.source = change.source


class Coverage(Model):
    first: date | None
    last: date | None
    gaps: tuple[Gap, ...]
    closing: int | None

    def covers(self, start: date, end: date) -> bool:
        return bool(
            self.first
            and self.last
            and self.first <= start
            and self.last.toordinal() >= end.toordinal() - 1
            and not any(g.before >= start and g.after < end for g in self.gaps)
        )


class _BalanceRow(Model):
    posted_date: date
    amount_cents: int
    balance_cents: int


def coverage(session: Session, account_id: int, as_of: date) -> Coverage:
    """CommBank's rows only, since Up gives no balance with a transaction (decision 146).

    A later overlapping export can repair a gap. Always check the current chain.
    """
    bank_account_id = commbank_id(session, account_id)
    if bank_account_id is None:
        return Coverage(first=None, last=None, gaps=(), closing=None)
    t = Transaction
    balances = session.execute(
        select(t.posted_date, t.amount_cents, t.balance_cents)
        .where(t.bank_account_id == bank_account_id, t.posted_date <= as_of)
        .order_by(t.posted_date)
    )
    rows = [
        _BalanceRow(posted_date=day, amount_cents=amount, balance_cents=balance)
        for day, amount, balance in balances
    ]
    gaps, closing = trace(rows)
    return Coverage(
        closing=closing,
        first=rows[0].posted_date if rows else None,
        last=rows[-1].posted_date if rows else None,
        gaps=tuple(gaps),
    )


def as_of(session: Session, account_id: int, today: date) -> date | None:
    """The last time Budgie got the owner's data, or None before the first export.

    Only the newest export counts (decision 145), so uploading an old file later
    cannot make the figures look fresher than they are. A later export that ends on
    the same day does count: no rows since then means quiet days, not missing ones.
    """
    received = session.scalar(
        select(Import.received_on)
        .where(
            Import.account_id == account_id,
            Import.source == "csv",
            Import.last_date.is_not(None),
        )
        .order_by(Import.last_date.desc(), Import.received_on.desc())
        .limit(1)
    )
    return min(received, today) if received else None


class DailyTotal(Model):
    day: date
    category: str
    cents: int


def daily_totals(session: Session, account_id: int, start: date, end: date) -> list[DailyTotal]:
    """Net by posted date and category, up to but excluding end."""
    t = Transaction
    rows = session.execute(
        select(t.posted_date, t.category, func.sum(t.amount_cents))
        .where(t.account_id == account_id, t.posted_date >= start, t.posted_date < end)
        .group_by(t.posted_date, t.category)
    )
    return [
        DailyTotal(day=day, category=category, cents=int(cents))
        for day, category, cents in rows
        if category
    ]


def category_totals(session: Session, account_id: int, start: date, end: date) -> dict[str, int]:
    """Signed totals for a half-open interval, including refunds on their posted dates."""
    t = Transaction
    # Unresolved debits reduce the flexible allowance even before the first
    # categorisation pass. An unidentified credit cannot increase it.
    category = func.coalesce(t.category, "uncategorised")
    rows = session.execute(
        select(category, func.sum(t.amount_cents))
        .where(
            t.account_id == account_id,
            t.posted_date >= start,
            t.posted_date < end,
            t.category.is_not(None) | (t.amount_cents < 0),
        )
        .group_by(category)
    )
    return {category: int(cents) for category, cents in rows if category is not None}


class Income(Model):
    total: int
    other: int


def confirmed_income(
    session: Session, account_id: int, start: date, end: date, payers: set[int]
) -> Income:
    """Other income requires an explicit choice. Unconfirmed payroll is only a candidate."""
    t = Transaction
    regular = t.merchant_id.in_(payers)
    total = func.sum(t.amount_cents)
    income, other = session.execute(
        select(total, total.filter(~regular | t.merchant_id.is_(None))).where(
            t.account_id == account_id,
            t.posted_date >= start,
            t.posted_date < end,
            t.category == "income",
            t.amount_cents > 0,
            regular | (t.source == "user"),
        )
    ).one()
    return Income(total=int(income or 0), other=int(other or 0))


def extra_pay(
    session: Session, account_id: int, start: date, end: date, payer: int, count: int
) -> int:
    """Money received after the regular cheques from this payer."""
    t = Transaction
    extra = (
        select(t.amount_cents)
        .where(
            t.account_id == account_id,
            t.merchant_id == payer,
            t.category == "income",
            t.amount_cents > 0,
            t.posted_date >= start,
            t.posted_date < end,
        )
        .order_by(t.posted_date, t.id.desc())
        .offset(count)
        .subquery()
    )
    return int(session.scalar(select(func.sum(extra.c.amount_cents))) or 0)
