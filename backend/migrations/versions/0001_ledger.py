"""The three tables Milestone 1 reads and writes (decisions 67 and 76).

Money is integer cents. Every table keeps an account column. Drafted from the
mapped classes and reviewed by hand. It creates what `0001_ledger.sql`
created before Alembic, with the same names.

Revision ID: 0001_ledger
Revises:
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_ledger"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("accounts_pkey")),
    )
    # One row per file taken in: its hash, dates and counts.
    # Never its name or its text, which can carry an account number (decision 61).
    op.create_table(
        "imports",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("first_date", sa.Date(), nullable=True),
        sa.Column("last_date", sa.Date(), nullable=True),
        sa.Column("rows_total", sa.Integer(), nullable=False),
        sa.Column("rows_new", sa.Integer(), nullable=False),
        sa.Column("rows_matched", sa.Integer(), nullable=False),
        sa.Column("rows_enriched", sa.Integer(), nullable=False),
        sa.Column("rows_unmatched", sa.Integer(), nullable=False),
        sa.Column("rows_ignored", sa.Integer(), nullable=False),
        sa.Column(
            "gaps",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("source IN ('csv', 'statement')", name=op.f("imports_source_check")),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("imports_account_id_fkey")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("imports_pkey")),
        sa.UniqueConstraint("account_id", "sha256", name=op.f("imports_account_id_sha256_key")),
    )
    op.create_table(
        "transactions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("posted_date", sa.Date(), nullable=False),
        sa.Column("purchase_date", sa.Date(), nullable=True),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("balance_cents", sa.BigInteger(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("raw_description", sa.Text(), nullable=True),
        sa.Column("created_by_import", sa.BigInteger(), nullable=False),
        sa.Column("enriched_by_import", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("transactions_account_id_fkey")
        ),
        sa.ForeignKeyConstraint(
            ["created_by_import"], ["imports.id"], name=op.f("transactions_created_by_import_fkey")
        ),
        sa.ForeignKeyConstraint(
            ["enriched_by_import"],
            ["imports.id"],
            name=op.f("transactions_enriched_by_import_fkey"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("transactions_pkey")),
    )
    # For the identity rule. Not unique: a balance can return to the same figure
    # in one day, and both rows are real (decision 63).
    op.create_index(
        "transactions_account_amount_balance_idx",
        "transactions",
        ["account_id", "amount_cents", "balance_cents"],
        unique=False,
    )
    op.create_index(
        "transactions_account_posted_date_idx",
        "transactions",
        ["account_id", "posted_date"],
        unique=False,
    )


def downgrade() -> None:
    # Forward only: undoing a migration means restoring a backup.
    raise NotImplementedError
