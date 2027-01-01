"""The schema for the chat's memory

LangGraph makes its own tables inside it, straight after the migrations run.

Revision ID: 0007_chat
Revises: 0006_threads
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007_chat"
down_revision: str | Sequence[str] | None = "0006_threads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA chat")


def downgrade() -> None:
    # Forward only: undoing a migration means restoring a backup.
    raise NotImplementedError
