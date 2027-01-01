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


class Affordability(Result):
    today: date
    # Repeated, so that a misread amount can be seen.
    amount: str
    affordable: Literal["yes", "no", "in_budget_but_cash_is_short"] | None = None
    left_after: str | None = None
    short_by: str | None = None
    already_overspent_by: str | None = None
    until_payday: date | None = None
    effect_on_savings: str | None = None
    # How far under the buffer the bank balance would end.
    cash_short_by: str | None = None
    warning: str | None = None


RateName = Literal["savings target", "average of recent finished cycles"]


class PastCycle(Model):
    first_day: date
    last_day: date
    saved: str
    target: str
    target_met: bool


class Pace(Model):
    """How long an amount takes at one rate of saving."""

    rate: RateName
    saved_each_cycle: str
    takes: str
    done_by: date | None = None


class GoalStatus(Result):
    today: date
    first_day: date | None = None
    last_day: date | None = None
    saved: str | None = None
    savings_target: str | None = None
    still_to_save: str | None = None
    recent_finished_cycles: tuple[PastCycle, ...] = ()
    amount: str | None = None
    already_saved: str | None = None
    amount_to_save: str | None = None
    how_long: tuple[Pace, ...] = ()
    assumes: str | None = None


class HoldBack(Model):
    line: str
    amount: str


class BalanceProjection(Result):
    today: date
    until_payday: date | None = None
    # From the newest transaction, so as old as `as_of`.
    last_known_balance: str | None = None
    bills_still_to_come: str | None = None
    still_to_save: str | None = None
    day_to_day_spending_expected: str | None = None
    expected_balance: str | None = None
    buffer: str | None = None
    falls_short_by: str | None = None
    # Spending that could wait, and what it would not cover.
    could_hold_back: tuple[HoldBack, ...] = ()
    still_short_after_that: str | None = None


RecurringKind = Literal["income", "bill", "subscription"]


class RecurringItem(Model):
    name: str
    kind: RecurringKind
    how_often: str
    usual_amount: str
    last_paid: date
    next_due: date | None = None
    due_but_not_seen_yet: date | None = None
    new_price: str | None = None
    missed_in_a_row: int | None = None
    confirmed: bool


class RecurringList(Model):
    # How many there are, before the list was cut short.
    count: int
    items: tuple[RecurringItem, ...]


class RecurringItems(Result):
    today: date
    regular: RecurringList | None = None
    # Every bill and subscription in `regular`, listed or not, spread evenly over the year.
    total_a_month: str | None = None
    total_a_year: str | None = None
    # Missed more than once in a row. Not in the totals.
    may_have_stopped: RecurringList | None = None
    # A pattern nobody has confirmed is a bill, such as a weekly coffee. Not in the totals.
    looks_regular_but_not_confirmed: RecurringList | None = None
