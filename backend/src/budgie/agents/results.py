"""What the lookups return. Amounts are display text, which Claude copies (decision 151)."""

from datetime import date
from typing import Literal

from budgie.model import Model


def dollars(cents: int) -> str:
    """An amount as shown: $1,234.50, or -$12.00."""
    return f"{'-' if cents < 0 else ''}${abs(cents) // 100:,}.{abs(cents) % 100:02}"


class Result(Model):
    """What every lookup returns: the last time Budgie got data, and what is missing."""

    as_of: date | None
    missing: tuple[str, ...] = ()


class Line(Model):
    name: str
    kind: Literal["fixed", "reserve", "flexible"] | None = None
    budget: str | None = None
    spent: str
    left: str | None = None
    over: str | None = None
    # A reserve line adds up over the year, so its dates differ from the cycle's.
    counted_from: date | None = None
    bills_not_seen_yet: int | None = None


class CycleOverview(Result):
    first_day: date
    last_day: date
    status: Literal["current", "finished"]
    figures_through: date | None = None
    lines: tuple[Line, ...] = ()
    total_spent: str | None = None
    income: str | None = None
    saved: str | None = None
    savings_target: str | None = None
    still_to_save: str | None = None


class Group(Model):
    name: str
    spent: str
    purchases: int
    spent_before: str | None = None
    more_than_before: str | None = None
    less_than_before: str | None = None


class Before(Model):
    first_day: date
    last_day: date
    total: str


class Spending(Result):
    first_day: date | None = None
    last_day: date | None = None
    # What the filters matched, by its own name.
    counting: tuple[str, ...] = ()
    total: str | None = None
    purchases: int | None = None
    groups: tuple[Group, ...] = ()
    groups_found: int | None = None
    compared_with: Before | None = None
    more_than_before: str | None = None
    less_than_before: str | None = None
    # The merchant types there are, when the one asked for is not among them.
    merchant_types: tuple[str, ...] = ()


class Row(Model):
    date: date
    name: str
    amount: str
    direction: Literal["out", "in"]
    category: str | None = None
    location: str | None = None
    memo: str | None = None
    bank_text: str


class Transactions(Result):
    first_day: date | None = None
    last_day: date | None = None
    found: int = 0
    total_out: str | None = None
    total_in: str | None = None
    rows: tuple[Row, ...] = ()
    merchant_types: tuple[str, ...] = ()


class HowWorkedOut(Model):
    income: str
    carried_over: str | None = None
    savings_target: str
    fixed_bills: str
    set_aside_for_later_bills: str | None = None
    already_spent: str


class CashCheck(Model):
    balance_before_payday: str
    buffer: str
    falls_short_by: str | None = None


class SafeToSpend(Result):
    today: date
    # Named "left in budget" when the cash check falls short (decision 165).
    safe_to_spend: str | None = None
    left_in_budget: str | None = None
    overspent_by: str | None = None
    until_payday: date | None = None
    how_worked_out: HowWorkedOut | None = None
    cash_check: CashCheck | None = None
    warning: str | None = None
