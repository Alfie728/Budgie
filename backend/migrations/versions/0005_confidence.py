"""Store numeric merchant confidence (decision 134)."""

import sqlalchemy as sa
from alembic import op

revision = "0005_confidence"
down_revision = "0004_plan_evidence"


def upgrade() -> None:
    # Preserve the old review split at the initial cutoff. Unknown scores stay NULL.
    op.alter_column(
        "merchants",
        "confidence",
        existing_type=sa.Text(),
        type_=sa.Double(),
        postgresql_using="""
            CASE confidence
                WHEN 'low' THEN 0.0
                WHEN 'medium' THEN 0.5
                WHEN 'high' THEN 1.0
                ELSE confidence::double precision
            END
        """,
    )
    op.create_check_constraint("confidence", "merchants", "confidence BETWEEN 0 AND 1")


def downgrade() -> None:
    raise NotImplementedError
