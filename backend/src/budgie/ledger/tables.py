"""The ledger's three tables, as mapped classes private to `ledger`.

Other modules never see these. `import_file` converts what it needs into the
Pydantic models of decision 75 before handing anything back (decision 89).
"""

from datetime import date, datetime
from typing import Any, Literal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

import budgie.accounts  # noqa: F401  The accounts table, which all three point at.
from budgie.db import Base

# Which kind of bank file an import was.
Source = Literal["csv", "statement"]
Bank = Literal["commbank", "up"]


class BankAccount(Base):
    """One account at a bank. All of a person's bank accounts feed one budget (decision 146)."""

    __tablename__ = "bank_accounts"
    __table_args__ = (
        CheckConstraint("bank IN ('commbank', 'up')", name="bank"),
        # What the other tables point at, so that a row and its bank account share a holder.
        UniqueConstraint("account_id", "id"),
        # An export does not say which account it came from, so there can be only one.
        Index(
            "bank_accounts_one_commbank_idx",
            "account_id",
            unique=True,
            postgresql_where=text("bank = 'commbank'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id"))
    bank: Mapped[Bank] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Import(Base):
    """One file taken in: its hash, dates and counts.

    Never its name or its text, which can carry an account number (decision 61).
    """

    __tablename__ = "imports"
    __table_args__ = (
        CheckConstraint("source IN ('csv', 'statement')", name="source"),
        UniqueConstraint("account_id", "sha256"),
        ForeignKeyConstraint(
            ["account_id", "bank_account_id"],
            ["bank_accounts.account_id", "bank_accounts.id"],
            name="import_bank_account_fk",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id"))
    bank_account_id: Mapped[int] = mapped_column(BigInteger)
    source: Mapped[Source] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(Text)
    first_date: Mapped[date | None] = mapped_column(Date)
    last_date: Mapped[date | None] = mapped_column(Date)
    # The day the file arrived, passed in by the caller. Empty only for a file with no rows.
    received_on: Mapped[date | None] = mapped_column(Date)
    rows_total: Mapped[int] = mapped_column(Integer)
    rows_new: Mapped[int] = mapped_column(Integer)
    rows_matched: Mapped[int] = mapped_column(Integer)
    rows_enriched: Mapped[int] = mapped_column(Integer)
    rows_unmatched: Mapped[int] = mapped_column(Integer)
    rows_ignored: Mapped[int] = mapped_column(Integer)
    gaps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "bank_account_id"],
            ["bank_accounts.account_id", "bank_accounts.id"],
            name="transaction_bank_account_fk",
        ),
        ForeignKeyConstraint(
            ["account_id", "merchant_id"],
            ["merchants.account_id", "merchants.id"],
            name="transaction_merchant_fk",
        ),
        ForeignKeyConstraint(
            ["account_id", "category"],
            ["categories.account_id", "categories.slug"],
            name="transaction_category_fk",
        ),
        # For the identity rule. Not unique: a balance can return to the same figure
        # in one day, and both rows are real (decision 63).
        Index(
            "transactions_account_amount_balance_idx",
            "account_id",
            "amount_cents",
            "balance_cents",
        ),
        Index("transactions_account_posted_date_idx", "account_id", "posted_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id"))
    bank_account_id: Mapped[int] = mapped_column(BigInteger)
    posted_date: Mapped[date] = mapped_column(Date)
    purchase_date: Mapped[date | None] = mapped_column(Date)
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    balance_cents: Mapped[int] = mapped_column(BigInteger)
    description: Mapped[str] = mapped_column(Text)
    raw_description: Mapped[str | None] = mapped_column(Text)
    created_by_import: Mapped[int] = mapped_column(BigInteger, ForeignKey("imports.id"))
    enriched_by_import: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("imports.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    override: Mapped[bool] = mapped_column(server_default=text("false"))
    merchant_id: Mapped[int | None] = mapped_column(BigInteger)
    merchant: Mapped[str | None]
    location: Mapped[str | None]
    memo: Mapped[str | None]
    category: Mapped[str | None]
    source: Mapped[Literal["user", "rule", "merchant", "model"] | None] = mapped_column(Text)
