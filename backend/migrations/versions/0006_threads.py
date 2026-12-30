"""Threads, their items, and the day each file arrived

Revision ID: 0006_threads
Revises: 0005_confidence
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_threads"
down_revision: str | Sequence[str] | None = "0005_confidence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("imports", sa.Column("received_on", sa.Date(), nullable=True))
    # Files already imported arrived on the day their row was written, in Sydney.
    op.execute(
        "UPDATE imports SET received_on = (created_at AT TIME ZONE 'Australia/Sydney')::date"
    )
    op.create_table(
        "threads",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("start", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("threads_account_id_fkey")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("threads_pkey")),
        sa.UniqueConstraint("account_id", "id", name=op.f("threads_account_id_id_key")),
        sa.UniqueConstraint(
            "account_id",
            "start",
            name=op.f("threads_account_id_start_key"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "thread_items",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("thread_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=True),
        sa.Column("trace_id", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "thread_id"],
            ["threads.account_id", "threads.id"],
            name=op.f("thread_items_account_id_fkey"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("thread_items_pkey")),
        sa.UniqueConstraint(
            "thread_id", "position", name=op.f("thread_items_thread_id_position_key")
        ),
    )


def downgrade() -> None:
    # Forward only: undoing a migration means restoring a backup.
    raise NotImplementedError
