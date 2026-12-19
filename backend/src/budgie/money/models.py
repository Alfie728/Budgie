"""Amounts are integer cents. Evidence is dated separately from the proposed cycle."""

from datetime import date
from typing import Literal

from pydantic import NonNegativeInt

from budgie import cycles, ledger
from budgie.cycles.calendar import Rhythm
from budgie.model import Model

Kind = Literal["fixed", "reserve", "flexible"]
Speed = Literal["now", "next bill", "months"]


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
    expected: int | None


class Line(Model):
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
        return self.cycle.share(self.regular_income) if self.regular_income is not None else None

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
    draft: Draft
    selection: Selection
    regular_target: NonNegativeInt
    regular_amounts: dict[str, NonNegativeInt]
    amounts: dict[str, NonNegativeInt]
    changes: dict[str, tuple[int | None, int]]
    target: NonNegativeInt
    balance: int
    buffer: NonNegativeInt


class Plan(Model):
    effective: date
    cycle: cycles.Cycle
    target: NonNegativeInt
    expected: NonNegativeInt
    categories: dict[str, str]
    amounts: dict[str, NonNegativeInt]
    kinds: dict[str, Kind]
    speeds: dict[str, Speed]
