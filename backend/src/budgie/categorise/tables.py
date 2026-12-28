"""Private mappings for account-scoped lookups."""

from datetime import date
from typing import Literal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from budgie.db import Base


class CategoryRow(Base):
    __tablename__ = "categories"
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id"), primary_key=True)
    slug: Mapped[str] = mapped_column(Text, primary_key=True)
    group: Mapped[str]
    name: Mapped[str]
    definition: Mapped[str]
    example: Mapped[str]
    spending: Mapped[bool]


Direction = Literal["in", "out"]


class Merchant(Base):
    """One lookup per brand, or per payee, direction and memo."""

    __tablename__ = "merchants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "correction"],
            ["categories.account_id", "categories.slug"],
            name="merchant_correction_fk",
        ),
        ForeignKeyConstraint(
            ["account_id", "category"],
            ["categories.account_id", "categories.slug"],
            name="merchant_category_fk",
        ),
        ForeignKeyConstraint(
            ["account_id", "type_slug"],
            ["merchant_types.account_id", "merchant_types.slug"],
            name="merchant_type_fk",
        ),
        ForeignKeyConstraint(
            ["account_id", "payee_default"],
            ["categories.account_id", "categories.slug"],
            name="merchant_default_fk",
        ),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence"),
        UniqueConstraint("account_id", "id"),
        UniqueConstraint("account_id", "key"),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id"))
    key: Mapped[str]
    name: Mapped[str]
    direction: Mapped[Direction | None] = mapped_column(Text)
    memo: Mapped[str | None]
    category: Mapped[str | None]
    type_slug: Mapped[str | None]
    confidence: Mapped[float | None]
    shown_week: Mapped[date | None]
    review: Mapped[Literal["unresolved", "low"] | None] = mapped_column(Text)
    confirmed_payer: Mapped[bool] = mapped_column(server_default=false())
    payee_default: Mapped[str | None]
    correction: Mapped[str | None]
    destination: Mapped[Literal["savings", "own_account_transfer"] | None] = mapped_column(Text)


class Alias(Base):
    __tablename__ = "merchant_aliases"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "merchant_id"], ["merchants.account_id", "merchants.id"]
        ),
    )
    account_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    evidence: Mapped[str] = mapped_column(primary_key=True)
    merchant_id: Mapped[int] = mapped_column(BigInteger)
    location: Mapped[str | None]
    rule: Mapped[str | None]


class TypeRow(Base):
    __tablename__ = "merchant_types"
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id"), primary_key=True)
    slug: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    definition: Mapped[str]
    status: Mapped[Literal["accepted", "provisional", "dismissed"]] = mapped_column(Text)
