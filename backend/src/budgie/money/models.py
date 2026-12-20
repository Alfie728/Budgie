"""Amounts are integer cents. Evidence is dated separately from the proposed cycle."""

from datetime import date
from typing import Literal

from pydantic import NonNegativeInt

from budgie import cycles, ledger, recurring
from budgie.cycles.calendar import Rhythm
from budgie.model import Model

from .pay import Wage

Kind = Literal["fixed", "reserve", "flexible"]
Speed = Literal["now", "next_bill", "months"]


class Choices(Model):
    """Wages are per cheque and income overrides the full cycle estimate.

    Combine maps spending categories to line slugs. Amounts, annual costs,
    kinds and speeds refer to those resulting lines.
    """

    primary: int | None = None
    payday: date | None = None
    income: NonNegativeInt | None = None
    amounts: dict[str, NonNegativeInt] = {}
    wages: dict[int, NonNegativeInt] = {}
    rhythm: Rhythm | None = None
    annual: dict[str, NonNegativeInt] = {}
    combine: dict[str, str] = {}
    speeds: dict[str, Speed] = {}
    kinds: dict[str, Kind] = {}


class Payer(Model):
    merchant_id: int
    usual: int | None
    rate: Wage | None
    expected: int | None


class Terms(Model):
    """The standing amount, independent of a temporary override."""

    cents: NonNegativeInt
    annual: NonNegativeInt | None
    since: date


class Line(Model):
    prior: Terms | None
    since: date
    slug: str
    categories: tuple[str, ...]
    amount: NonNegativeInt | None
    history: tuple[int, ...]
    spending_weeks: tuple[int, ...]
    mixed: bool
    fixed_annual: int
    kind: Kind
    speed: Speed
    annual: NonNegativeInt
    # A reserve line with no dated bill can confirm last year's charge as one.
    suggested: recurring.Item | None = None


class Level(Model):
    name: Literal["Hold", "Break even", "Steady", "Stretch"]
    target: NonNegativeInt
    balance: int
    amounts: dict[str, NonNegativeInt]
    limit: int | None = None
    weeks: int | None = None


class Draft(Model):
    account_id: int
    as_of: date
    first_posted: date | None
    last_posted: date | None
    gaps: tuple[ledger.Gap, ...]
    choices: Choices
    cycle: cycles.Cycle
    payers: tuple[Payer, ...]
    income: int
    other_income: int
    saved: int
    extra_pay: int
    regular_income: int | None
    lines: tuple[Line, ...]
    levels: tuple[Level, ...]
    reasons: dict[str, str]

    @property
    def expected(self) -> int | None:
        return self.income_for(self.cycle)

    def income_for(self, cycle: cycles.Cycle) -> int | None:
        if self.choices.income is not None:
            return cycle.share(self.choices.income)
        if self.regular_income is None:
            return None
        return sum(p.rate.share(cycle) for p in self.payers if p.rate)

    @property
    def buffer(self) -> int | None:
        return self.cycle.settings.buffer

    @property
    def amounts(self) -> dict[str, int | None]:
        return {line.slug: line.amount for line in self.lines}


class Selection(Model):
    """Choose one level or a custom target. Edited amounts last until the
    exclusive cycle boundary, or indefinitely when until is omitted.
    """

    level: Literal["Hold", "Break even", "Steady", "Stretch"] | None = None
    target: NonNegativeInt | None = None
    buffer: NonNegativeInt | None = None
    amounts: dict[str, NonNegativeInt] = {}
    until: date | None = None


class PlanPreview(Model):
    standing: dict[str, Terms]
    resumed_balance: int | None
    draft: Draft
    selection: Selection
    regular_target: NonNegativeInt
    regular_amounts: dict[str, NonNegativeInt]
    amounts: dict[str, NonNegativeInt]
    changes: dict[str, tuple[int | None, int]]
    target: NonNegativeInt
    balance: int
    buffer: NonNegativeInt


class ApprovedLine(Model):
    kind: Kind
    speed: Speed
    amount: NonNegativeInt
    categories: tuple[str, ...]


class Plan(Model):
    effective: date
    cycle: cycles.Cycle
    target: NonNegativeInt
    expected: NonNegativeInt
    lines: dict[str, ApprovedLine]

    @property
    def categories(self) -> dict[str, str]:
        return {category: slug for slug, line in self.lines.items() for category in line.categories}

    @property
    def amounts(self) -> dict[str, int]:
        return {slug: line.amount for slug, line in self.lines.items()}

    @property
    def kinds(self) -> dict[str, Kind]:
        return {slug: line.kind for slug, line in self.lines.items()}

    @property
    def speeds(self) -> dict[str, Speed]:
        return {slug: line.speed for slug, line in self.lines.items()}
