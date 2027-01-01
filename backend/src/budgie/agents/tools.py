"""The tools Claude can choose from (decision 151), and what it is told about each."""

import json
from collections.abc import Callable
from datetime import date
from typing import Annotated, Literal

from langchain.tools import ToolRuntime, tool
from langchain_core.tools import BaseTool
from pydantic import Field
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from budgie.categorise.taxonomy_v1 import CATEGORIES
from budgie.model import Model
from budgie.privacy import mask_all

from . import lookups
from .periods import resolve
from .results import RecurringKind, Result

# A billion dollars. Anything larger is a slip.
_MOST = 1e9
_SPENDING = ", ".join(c.name for c in CATEGORIES if c.spending)


class Context(Model):
    """Who is asking, and when. Claude never sees or chooses these."""

    account: int
    today: date


Runtime = ToolRuntime[Context]


Cycle = Annotated[
    str,
    Field(
        description='"current" for the cycle containing today, "previous" for the one before it, '
        "or any date inside the cycle as YYYY-MM-DD"
    ),
]
From = Annotated[date | None, Field(description="First day, in place of a period")]
To = Annotated[date | None, Field(description="Last day, in place of a period")]
Category = Annotated[str | None, Field(description=f"One category: {_SPENDING}")]
Merchant = Annotated[str | None, Field(description="Part of one shop's name")]
MerchantType = Annotated[
    str | None,
    Field(description='A merchant type in the person\'s own words, such as "bubble tea"'),
]


def build(engine: Engine) -> list[BaseTool]:
    """The lookups on a database that refuses writes. Each call opens its own session,
    because Claude can ask for several at once and they run side by side."""

    def read(runtime: Runtime, lookup: Callable[[Session, int, date], Result]) -> str:
        """Run one lookup and hide any account or card number in it (decision 155)."""
        with Session(engine) as session:
            result = lookup(session, runtime.context.account, runtime.context.today)
        found = result.model_dump(mode="json", exclude_none=True)
        said = {key: mask_all(value) for key, value in found.items() if value != []}
        return json.dumps(said, ensure_ascii=False)

    @tool
    def get_cycle_overview(runtime: Runtime, cycle: Cycle = "current") -> str:
        """The budget table for one cycle: each line's budget, what was spent and what is left
        or over, plus income, savings against the target and total spending. Use it for "how is
        my budget going?" or "where did I go over?". For what can still be spent today, use
        get_safe_to_spend."""
        return read(runtime, lambda s, account, today: lookups.overview(s, account, today, cycle))

    @tool
    def get_spending(
        runtime: Runtime,
        period: Cycle = "current",
        date_from: From = None,
        date_to: To = None,
        group_by: lookups.GroupBy = "category",
        category: Category = None,
        merchant: Merchant = None,
        merchant_type: MerchantType = None,
        compare: Annotated[
            bool,
            Field(
                description="Also compare with the cycle before, up to the same day, or with "
                "the same number of days just before when dates are given"
            ),
        ] = False,
        limit: Annotated[int, Field(ge=1, le=20)] = 10,
    ) -> str:
        """What was spent over some dates, in total and by group, with refunds taken off. Filter
        by category, by one shop or by a merchant type. Use it for "what did I spend on eating
        out?", "how much on bubble tea?" or "more than last month?". The period can also be "all"
        for the whole history."""

        def lookup(session: Session, account: int, today: date) -> Result:
            dates = resolve(session, account, today, period, date_from, date_to)
            return lookups.spending(
                session,
                account,
                today,
                dates,
                period=None if date_from or date_to else period,
                group_by=group_by,
                category=category,
                merchant=merchant,
                merchant_type=merchant_type,
                compare=compare,
                limit=limit,
            )

        return read(runtime, lookup)

    @tool
    def find_transactions(
        runtime: Runtime,
        text: Annotated[
            str | None, Field(description="Words in the shop, payee, memo or bank text")
        ] = None,
        period: Cycle = "all",
        date_from: From = None,
        date_to: To = None,
        category: Category = None,
        merchant_type: MerchantType = None,
        direction: Annotated[
            Literal["out", "in"] | None, Field(description="Money out or money in")
        ] = None,
        amount: Annotated[float | None, Field(description="An exact amount in dollars")] = None,
        at_least: Annotated[float | None, Field(description="In dollars")] = None,
        at_most: Annotated[float | None, Field(description="In dollars")] = None,
        sort: Literal["newest", "oldest", "largest"] = "newest",
        limit: Annotated[int, Field(ge=1, le=20)] = 10,
    ) -> str:
        """Single transactions, money in and out. Use it to say what a charge was, to list what a
        figure is made of, or to find the largest purchases. The period is "all" unless given, so
        it searches the whole history."""

        def lookup(session: Session, account: int, today: date) -> Result:
            return lookups.transactions(
                session,
                account,
                resolve(session, account, today, period, date_from, date_to),
                text=text,
                category=category,
                merchant_type=merchant_type,
                direction=direction,
                amount=amount,
                at_least=at_least,
                at_most=at_most,
                sort=sort,
                limit=limit,
            )

        return read(runtime, lookup)

    @tool
    def get_safe_to_spend(runtime: Runtime) -> str:
        """What can still be spent from today until the next payday while meeting the savings
        target, how it was worked out, and whether the bank balance covers it. Always about today,
        whichever cycle the thread is for."""
        return read(runtime, lookups.safe_to_spend)

    @tool
    def check_affordability(
        runtime: Runtime,
        amount: Annotated[float, Field(ge=0.01, le=_MOST, description="What it costs, in dollars")],
        by: Annotated[
            date | None, Field(description="The day it would be bought, when one was given")
        ] = None,
    ) -> str:
        """Whether one purchase fits in what is safe to spend before the next payday, what would
        be left, and whether the bank balance covers it. Use it for "can I afford a $180
        jacket?". For something to save up for over months, use get_goal_status."""
        return read(
            runtime, lambda s, account, today: lookups.affordability(s, account, today, amount, by)
        )

    @tool
    def get_goal_status(
        runtime: Runtime,
        amount: Annotated[
            float | None,
            Field(ge=0.01, le=_MOST, description="An amount to save up for, in dollars"),
        ] = None,
        already_saved: Annotated[
            float | None,
            Field(ge=0, le=_MOST, description="What the person said they already have towards it"),
        ] = None,
    ) -> str:
        """What was saved this cycle and in recent ones, against the savings target. With an
        amount, also how long it takes to save, at the target and at what was really saved
        lately. Use it for "how is my saving going?" or "how long to save up for a $30,000
        car?"."""
        return read(
            runtime,
            lambda s, account, today: lookups.goal_status(s, account, today, amount, already_saved),
        )

    @tool
    def project_balance(
        runtime: Runtime,
        until: Annotated[
            date | None, Field(description="The day asked about, when one was given")
        ] = None,
    ) -> str:
        """The bank balance expected just before the next payday, after the bills still to come,
        the saving still to do and day-to-day spending, and any shortfall. Use it for "will I run
        short before payday?"."""
        return read(runtime, lambda s, account, today: lookups.balance(s, account, today, until))

    @tool
    def list_recurring(
        runtime: Runtime,
        kind: Annotated[
            RecurringKind | None, Field(description="Only one kind, or all of them")
        ] = None,
        limit: Annotated[int, Field(ge=1, le=20)] = 10,
    ) -> str:
        """Regular bills, subscriptions and pay: how often, the usual amount, when each is next
        due, and what the bills and subscriptions come to in a month and a year. The totals leave
        out anything that may have stopped, and bills nobody has confirmed."""
        return read(
            runtime,
            lambda s, account, today: lookups.recurring_items(s, account, today, kind, limit),
        )

    return [
        get_cycle_overview,
        get_spending,
        find_transactions,
        get_safe_to_spend,
        check_affordability,
        get_goal_status,
        project_balance,
        list_recurring,
    ]
