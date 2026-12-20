"""One true history: what the persona did, when it posted, and the balance it left.

Every file the generator writes is derived from this history (decision 69).
"""

import calendar
import random
from datetime import date, timedelta
from typing import Literal

from budgie.model import Model

Kind = Literal["card", "transfer", "pay", "direct-debit", "fee"]
# What an event was planted as. Evals score detection against these.
Label = Literal[
    "registration",
    "refund",
    "bonus",
    "meal",
    "quarterly bill",
    "income",
    "rent",
    "habit: food delivery",
    "habit: tea",
    "habit: fast food",
    "subscription",
    "decoy: holiday week",
    "decoy: weekly charge",
    "awkward: identical coffees",
    "awkward: twin rows",
    "awkward: comma",
    "awkward: own account",
    "awkward: large one-off",
    "awkward: overdraw fee",
    "everyday",
]

# A card purchase posts this many days later, with these weights out of 12: two days
# about half the time, three days a quarter of the time, and one, four or five otherwise.
_CARD_LAGS = (1, 2, 3, 4, 5)
_CARD_LAG_WEIGHTS = (1, 6, 3, 1, 1)
# Nothing posts on a Sunday or a Monday, so weekend purchases pile onto Tuesday.
_NO_POSTING = (calendar.SUNDAY, calendar.MONDAY)


class Plant(Model):
    brand: str
    category: str
    merchant_type: str | None = None
    pair: tuple[str, str] | None = None
    schedule: Literal["weekly", "fortnightly", "monthly", "quarterly", "yearly"] | None = None


class TrueEvent(Plant):
    """One thing the persona did, as the answer key records it."""

    purchase_date: date
    posted_date: date
    kind: Kind
    label: Label
    # The description as the export prints it.
    description: str
    amount_cents: int


class HistoryRow(Model):
    """A true event with what the statement prints for it and the balance it left."""

    event: TrueEvent
    # The statement's text lines for the row, without its Value Date.
    statement_text: list[str]
    balance_cents: int


class Planned(Model):
    """An event before its balance is known."""

    event: TrueEvent
    statement_text: list[str]
    # Rows posted on the same day appear in this order.
    order: tuple[int, ...]


def card_posting(rng: random.Random, purchased: date) -> date:
    """The day a card purchase posts."""
    lag = rng.choices(_CARD_LAGS, _CARD_LAG_WEIGHTS)[0]
    return next_posting_day(purchased + timedelta(days=lag))


def is_posting_day(day: date) -> bool:
    return day.weekday() not in _NO_POSTING


def next_posting_day(day: date) -> date:
    """This day if anything posts on it, or else the next day that does."""
    while not is_posting_day(day):
        day += timedelta(days=1)
    return day


def with_balances(planned: list[Planned], opening_cents: int) -> list[HistoryRow]:
    """The history in posting order, each row with the balance it left."""
    rows: list[HistoryRow] = []
    balance = opening_cents
    for item in sorted(planned, key=lambda item: (item.event.posted_date, item.order)):
        balance += item.event.amount_cents
        rows.append(
            HistoryRow(event=item.event, statement_text=item.statement_text, balance_cents=balance)
        )
    return rows
