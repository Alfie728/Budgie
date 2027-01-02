"""Bank accounts under the one account, with everything so far moved to CommBank

Revision ID: 0008_bank_accounts
Revises: 0007_chat
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_bank_accounts"
down_revision: str | Sequence[str] | None = "0007_chat"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "bank_accounts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("bank", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("bank IN ('commbank', 'up')", name=op.f("bank_accounts_bank_check")),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("bank_accounts_account_id_fkey")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("bank_accounts_pkey")),
        sa.UniqueConstraint("account_id", "id", name=op.f("bank_accounts_account_id_id_key")),
    )
    op.create_index(
        "bank_accounts_one_commbank_idx",
        "bank_accounts",
        ["account_id"],
        unique=True,
        postgresql_where=sa.text("bank = 'commbank'"),
    )
    # Until now every file came from CommBank, and every row from a file.
    op.execute(
        "INSERT INTO bank_accounts (account_id, bank)"
        " SELECT DISTINCT account_id, 'commbank' FROM imports ORDER BY account_id"
    )
    for table, name in (
        ("imports", "import_bank_account_fk"),
        ("transactions", "transaction_bank_account_fk"),
    ):
        op.add_column(table, sa.Column("bank_account_id", sa.BigInteger(), nullable=True))
        op.execute(
            f"UPDATE {table} SET bank_account_id = bank_accounts.id FROM bank_accounts"
            f" WHERE bank_accounts.account_id = {table}.account_id"
        )
        # Also the proof that no row was left behind: one without a bank account stops it here.
        op.alter_column(table, "bank_account_id", nullable=False)
        op.create_foreign_key(
            name,
            table,
            "bank_accounts",
            ["account_id", "bank_account_id"],
            ["account_id", "id"],
        )


def downgrade() -> None:
    # Forward only: undoing a migration means restoring a backup.
    raise NotImplementedError
