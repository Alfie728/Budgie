"""A plan version starts on a cycle boundary. The next version ends it."""

from datetime import date

from sqlalchemy import BigInteger, ForeignKeyConstraint, String, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from budgie.db import Base

from .models import Kind, Speed


class _Version:
    account_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    effective: Mapped[date] = mapped_column(primary_key=True)


class Goal(_Version, Base):
    __tablename__ = "savings_goals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "effective"], ["cycle_settings.account_id", "cycle_settings.effective"]
        ),
    )
    target: Mapped[int] = mapped_column(BigInteger)
    expected: Mapped[int] = mapped_column(BigInteger)


class BudgetLine(_Version, Base):
    __tablename__ = "budget_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "effective"], ["savings_goals.account_id", "savings_goals.effective"]
        ),
    )
    slug: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[Kind] = mapped_column(String)
    speed: Mapped[Speed] = mapped_column(String)


def _line_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["account_id", "effective", "slug"],
        ["budget_lines.account_id", "budget_lines.effective", "budget_lines.slug"],
    )


class CategoryMapping(_Version, Base):
    __tablename__ = "category_mappings"
    __table_args__ = (
        _line_fk(),
        ForeignKeyConstraint(
            ["account_id", "category"],
            ["categories.account_id", "categories.slug"],
            name="mapped_category_fk",
        ),
    )
    category: Mapped[str] = mapped_column(primary_key=True)
    slug: Mapped[str]


class Amount(_Version, Base):
    __tablename__ = "budget_amounts"
    __table_args__ = (_line_fk(),)
    slug: Mapped[str] = mapped_column(primary_key=True)
    cents: Mapped[int] = mapped_column(BigInteger)
    annual: Mapped[int | None] = mapped_column(BigInteger)
    since: Mapped[date]
    temporary: Mapped[int | None] = mapped_column(BigInteger)
    until: Mapped[date | None]


def previous_amounts(session: Session, account_id: int, as_of: date) -> dict[str, Amount]:
    effective = (
        select(func.max(Goal.effective))
        .where(Goal.account_id == account_id, Goal.effective <= as_of)
        .scalar_subquery()
    )
    rows = session.scalars(
        select(Amount).where(Amount.account_id == account_id, Amount.effective == effective)
    )
    return {r.slug: r for r in rows}


class BudgetPayer(_Version, Base):
    __tablename__ = "budget_payers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "effective"], ["savings_goals.account_id", "savings_goals.effective"]
        ),
        ForeignKeyConstraint(
            ["account_id", "merchant_id"],
            ["merchants.account_id", "merchants.id"],
            name="budget_payer_merchant_fk",
        ),
    )
    merchant_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    anchor: Mapped[date]
    rhythm: Mapped[str]
    cents: Mapped[int] = mapped_column(BigInteger)
