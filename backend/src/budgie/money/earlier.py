"""Periods from before the first budget, worked out for display only (decision 144).

They are never saved, and nothing else in the domain can see them.
"""

from datetime import date
from typing import Literal

from sqlalchemy.orm import Session

from budgie import categorise, cycles, ledger, recurring
from budgie.cycles.calendar import DAY, Schedule
from budgie.model import Model


class Period(Model):
    start: date
    end: date


Basis = Literal["budget", "payday", "calendar"]


class Earlier(Model):
    """`basis` says what the dates were counted from.

    `budget`: back from the first budget's own cycle. `payday`: from the largest
    regular pay found. `calendar`: calendar months, when no payday was found.
    """

    basis: Basis
    schedule: Schedule

    def containing(self, day: date) -> Period:
        start = self.schedule.containing(day)
        return Period(start=start, end=self.schedule.shift(start, 1))


def earlier(session: Session, account_id: int, as_of: date, first: cycles.Cycle | None) -> Earlier:
    if first:
        return Earlier(basis="budget", schedule=first.settings.schedule())
    pay = [
        item
        for item in recurring.detect(session, account_id, as_of).items
        if item.kind == "income" and not item.needs_review
    ]
    if not pay:
        months = Schedule(rhythm="monthly", anchor=as_of.replace(day=1))
        return Earlier(basis="calendar", schedule=months)
    main = max(pay, key=lambda item: (item.amount, -item.merchant_id))
    assert main.rhythm != "quarterly" and main.rhythm != "yearly", "Pay is weekly to monthly"
    # The fitted payday, not the last posting, so pay on the 31st stays on the 31st.
    settings = cycles.Settings(rhythm=main.rhythm, payday=main.anchor, buffer=None)
    return Earlier(basis="payday", schedule=settings.schedule())


def purchases(
    session: Session, account_id: int, start: date, through: date
) -> list[ledger.Movement]:
    """The rows behind `spending`, refunds included. Each one has its category."""
    outgoing = {c.slug for c in categorise.categories(session, account_id) if c.spending}
    rows = []
    for row in ledger.movements(session, account_id, start=start, through=through):
        if row.category is None and row.amount_cents < 0:
            row = row.model_copy(update={"category": "uncategorised"})
        if row.category in outgoing:
            rows.append(row)
    return rows


def spending(session: Session, account_id: int, start: date, through: date) -> dict[str, int]:
    """What each spending category cost, with refunds taken off."""
    outgoing = {c.slug for c in categorise.categories(session, account_id) if c.spending}
    totals = ledger.category_totals(session, account_id, start, through + DAY)
    return {slug: -cents for slug, cents in totals.items() if slug in outgoing}
