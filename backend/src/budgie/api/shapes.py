"""What the screen receives. Amounts are whole cents, and every `end` is exclusive."""

from datetime import date
from typing import Annotated, Literal

from pydantic import Field

from budgie.ledger import Gap
from budgie.model import Model
from budgie.money import Kind, Projection
from budgie.threads import ThreadItem


class Period(Model):
    start: date
    end: date
    status: Literal["current", "finished"]


class CycleThread(Period):
    key: str


class Sidebar(Model):
    """Every cycle since the first budget, newest first. Setup is always there."""

    as_of: date | None
    cycles: tuple[CycleThread, ...]


class ThreadView(Model):
    """`key` is `setup` or the cycle's start date, never `current`."""

    key: str
    cycle: Period | None
    items: tuple[ThreadItem, ...]


class PanelPeriod(Period):
    """The dates a panel page covers, and how fresh its figures are.

    `through` is the last day the figures include: the as-of date, or the
    period's own last day when that came first. It is None when the data stops
    before the period starts.
    """

    today: date
    as_of: date | None
    newest: date | None
    through: date | None
    previous: date | None
    next: date | None
    gaps: tuple[Gap, ...]


class BudgetRow(Model):
    slug: str
    name: str
    categories: tuple[str, ...]
    kind: Kind
    # Reserve lines add up from the start of the year, or from the first budget.
    since: date
    budget: int | None
    actual: int
    difference: int | None
    missing: int | None
    changed: int
    extra: int


class SafeToSpend(Model):
    remaining: int
    available: int
    carry: int
    target: int
    fixed: int
    reserve: int
    spent: int
    extra_pay: int


Withheld = Literal["gap", "payday", "closing_balance"]


class BudgetOverview(PanelPeriod):
    """A cycle with a confirmed budget.

    What is left always means today (decision 149), so `safe_to_spend` and
    `cash` are only ever filled for the current cycle. `withheld` says why one
    of them is missing there.
    """

    kind: Literal["budget"] = "budget"
    lines: tuple[BudgetRow, ...]
    income: int
    saved: int
    target: int
    next_payday: date | None
    safe_to_spend: SafeToSpend | None
    cash: Projection | None
    withheld: tuple[Withheld, ...]


class SpendingRow(Model):
    slug: str
    name: str
    spent: int


class SpendingOverview(PanelPeriod):
    """A period from before the first budget: spending only."""

    kind: Literal["spending"] = "spending"
    basis: Literal["budget", "payday", "calendar"]
    # Whether a budget exists at all, so "before your first budget" is true.
    budget_exists: bool
    lines: tuple[SpendingRow, ...]
    total: int


class NoDataOverview(PanelPeriod):
    """Budgie's data stops before this period starts, so there is nothing to total."""

    kind: Literal["no_data"] = "no_data"


Overview = Annotated[
    BudgetOverview | SpendingOverview | NoDataOverview, Field(discriminator="kind")
]


class CategoryChoice(Model):
    slug: str
    name: str
    group: str


class TransactionRow(Model):
    """`merchant_id` is None when Budgie could not tell who was paid."""

    id: int
    date: date
    name: str
    memo: str | None
    location: str | None
    amount: int
    category: str | None
    merchant_id: int | None
    # The category was chosen for this purchase alone.
    single: bool


class ReviewRow(Model):
    transaction: TransactionRow
    reason: Literal["unresolved", "low"]


class Transactions(PanelPeriod):
    rows: tuple[TransactionRow, ...]
    review: tuple[ReviewRow, ...]
    categories: tuple[CategoryChoice, ...]


class CategoryChange(Model):
    category: str
