"""Account categories, merchant lookups and ledger resolutions (decisions 105–110).

Revision ID: 0002_categorise
Revises: 0001_ledger
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_categorise"
down_revision: str | Sequence[str] | None = "0001_ledger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "categories",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("group", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("definition", sa.String(), nullable=False),
        sa.Column("example", sa.String(), nullable=False),
        sa.Column("spending", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("categories_account_id_fkey")
        ),
        sa.PrimaryKeyConstraint("account_id", "slug", name=op.f("categories_pkey")),
    )
    op.create_table(
        "merchant_types",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("slug", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("definition", sa.String(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("merchant_types_account_id_fkey")
        ),
        sa.PrimaryKeyConstraint("account_id", "slug", name=op.f("merchant_types_pkey")),
    )
    op.create_table(
        "merchants",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=True),
        sa.Column("memo", sa.String(), nullable=True),
        sa.Column("category", sa.String(), nullable=True),
        sa.Column("type_slug", sa.String(), nullable=True),
        sa.Column("confidence", sa.Text(), nullable=True),
        sa.Column("shown_week", sa.Date(), nullable=True),
        sa.Column("review", sa.Text(), nullable=True),
        sa.Column("payee_default", sa.String(), nullable=True),
        sa.Column("correction", sa.String(), nullable=True),
        sa.Column("destination", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["account_id", "category"],
            ["categories.account_id", "categories.slug"],
            name="merchant_category_fk",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "correction"],
            ["categories.account_id", "categories.slug"],
            name="merchant_correction_fk",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "payee_default"],
            ["categories.account_id", "categories.slug"],
            name="merchant_default_fk",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "type_slug"],
            ["merchant_types.account_id", "merchant_types.slug"],
            name="merchant_type_fk",
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("merchants_account_id_fkey")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("merchants_pkey")),
        sa.UniqueConstraint("account_id", "id", name=op.f("merchants_account_id_id_key")),
        sa.UniqueConstraint("account_id", "key", name=op.f("merchants_account_id_key_key")),
    )
    op.create_table(
        "merchant_aliases",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("evidence", sa.String(), nullable=False),
        sa.Column("merchant_id", sa.BigInteger(), nullable=False),
        sa.Column("location", sa.String(), nullable=True),
        sa.Column("rule", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(
            ["account_id", "merchant_id"],
            ["merchants.account_id", "merchants.id"],
            name=op.f("merchant_aliases_account_id_fkey"),
        ),
        sa.PrimaryKeyConstraint("account_id", "evidence", name=op.f("merchant_aliases_pkey")),
    )
    op.add_column(
        "transactions",
        sa.Column("override", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column("transactions", sa.Column("merchant_id", sa.BigInteger(), nullable=True))
    op.add_column("transactions", sa.Column("merchant", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("location", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("memo", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("category", sa.String(), nullable=True))
    op.add_column("transactions", sa.Column("source", sa.Text(), nullable=True))
    op.create_foreign_key(
        "transaction_merchant_fk",
        "transactions",
        "merchants",
        ["account_id", "merchant_id"],
        ["account_id", "id"],
    )
    op.create_foreign_key(
        "transaction_category_fk",
        "transactions",
        "categories",
        ["account_id", "category"],
        ["account_id", "slug"],
    )
    from budgie.categorise.taxonomy_v1 import seed

    connection = op.get_bind()
    for account_id in connection.scalars(sa.text("SELECT id FROM accounts")):
        seed(connection, account_id)


def downgrade() -> None:
    # Forward only: undoing a migration means restoring a backup.
    raise NotImplementedError
