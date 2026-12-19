"""Recurring payments, dated cycles and confirmed plans

Revision ID: 0003_plan
Revises: 0002_categorise
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_plan"
down_revision: str | Sequence[str] | None = "0002_categorise"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cycle_settings",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("effective", sa.Date(), nullable=False),
        sa.Column("rhythm", sa.String(), nullable=False),
        sa.Column("payday", sa.Date(), nullable=False),
        sa.Column("buffer", sa.BigInteger(), nullable=False),
        sa.Column("primary", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(
            ["account_id", "primary"],
            ["merchants.account_id", "merchants.id"],
            name="primary_payer_fk",
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("cycle_settings_account_id_fkey")
        ),
        sa.PrimaryKeyConstraint("account_id", "effective", name=op.f("cycle_settings_pkey")),
    )
    op.create_table(
        "recurring",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("merchant_id", sa.BigInteger(), nullable=False),
        sa.Column("incoming", sa.Boolean(), nullable=False),
        sa.Column("confirmed_on", sa.Date(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id", "merchant_id"],
            ["merchants.account_id", "merchants.id"],
            name=op.f("recurring_account_id_fkey"),
        ),
        sa.PrimaryKeyConstraint(
            "account_id", "merchant_id", "incoming", name=op.f("recurring_pkey")
        ),
    )
    op.create_table(
        "cycles",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("start", sa.Date(), nullable=False),
        sa.Column("end", sa.Date(), nullable=False),
        sa.Column("effective", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id", "effective"],
            ["cycle_settings.account_id", "cycle_settings.effective"],
            name=op.f("cycles_account_id_fkey"),
        ),
        sa.PrimaryKeyConstraint("account_id", "start", name=op.f("cycles_pkey")),
    )
    op.create_table(
        "savings_goals",
        sa.Column("target", sa.BigInteger(), nullable=False),
        sa.Column("expected", sa.BigInteger(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("effective", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id", "effective"],
            ["cycle_settings.account_id", "cycle_settings.effective"],
            name=op.f("savings_goals_account_id_fkey"),
        ),
        sa.PrimaryKeyConstraint("account_id", "effective", name=op.f("savings_goals_pkey")),
    )
    op.create_table(
        "budget_lines",
        sa.Column("slug", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("speed", sa.String(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("effective", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id", "effective"],
            ["savings_goals.account_id", "savings_goals.effective"],
            name=op.f("budget_lines_account_id_fkey"),
        ),
        sa.PrimaryKeyConstraint("slug", "account_id", "effective", name=op.f("budget_lines_pkey")),
    )
    op.create_table(
        "budget_amounts",
        sa.Column("slug", sa.String(), nullable=False),
        sa.Column("cents", sa.BigInteger(), nullable=False),
        sa.Column("annual", sa.BigInteger(), nullable=True),
        sa.Column("since", sa.Date(), nullable=False),
        sa.Column("temporary", sa.BigInteger(), nullable=True),
        sa.Column("until", sa.Date(), nullable=True),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("effective", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id", "effective", "slug"],
            ["budget_lines.account_id", "budget_lines.effective", "budget_lines.slug"],
            name=op.f("budget_amounts_account_id_fkey"),
        ),
        sa.PrimaryKeyConstraint(
            "slug", "account_id", "effective", name=op.f("budget_amounts_pkey")
        ),
    )
    op.create_table(
        "category_mappings",
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("slug", sa.String(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("effective", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id", "category"],
            ["categories.account_id", "categories.slug"],
            name="mapped_category_fk",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "effective", "slug"],
            ["budget_lines.account_id", "budget_lines.effective", "budget_lines.slug"],
            name=op.f("category_mappings_account_id_fkey"),
        ),
        sa.PrimaryKeyConstraint(
            "category", "account_id", "effective", name=op.f("category_mappings_pkey")
        ),
    )


def downgrade() -> None:
    # Forward only: undoing a migration means restoring a backup.
    raise NotImplementedError
