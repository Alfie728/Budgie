"""Keep approved wages per plan, scope payer confirmations and normalise line speeds."""

import sqlalchemy as sa
from alembic import op

revision = "0004_plan_evidence"
down_revision = "0003_plan"


def upgrade() -> None:
    op.execute("UPDATE budget_lines SET speed = 'next_bill' WHERE speed = 'next bill'")
    op.create_table(
        "budget_payers",
        sa.Column("merchant_id", sa.BigInteger(), nullable=False),
        sa.Column("anchor", sa.Date(), nullable=False),
        sa.Column("rhythm", sa.String(), nullable=False),
        sa.Column("cents", sa.BigInteger(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("effective", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("merchant_id", "account_id", "effective"),
        sa.ForeignKeyConstraint(
            ["account_id", "effective"], ["savings_goals.account_id", "savings_goals.effective"]
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "merchant_id"],
            ["merchants.account_id", "merchants.id"],
            name="budget_payer_merchant_fk",
        ),
    )
    op.add_column(
        "merchants",
        sa.Column("confirmed_payer", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    # Only the old confirmation of an unclassified incoming payment created
    # a brand-wide income correction. Transfer pairs already include direction.
    op.execute("""
        UPDATE merchants AS m
        SET confirmed_payer = true, correction = NULL
        FROM recurring AS r
        WHERE r.account_id = m.account_id AND r.merchant_id = m.id AND r.incoming
          AND m.direction IS NULL AND m.correction = 'income'
          AND (r.evidence::jsonb -> 'category') = 'null'::jsonb
    """)
    # Restore a known spending category when available. The next local
    # categorisation pass can resolve any remaining unknowns.
    op.execute("""
        UPDATE transactions AS t
        SET category = CASE WHEN c.spending THEN c.slug
                            WHEN t.amount_cents < 0 THEN 'uncategorised' END,
            source = CASE WHEN c.spending THEN 'merchant' END
        FROM merchants AS m LEFT JOIN categories AS c
          ON c.account_id = m.account_id AND c.slug = m.category
        WHERE t.account_id = m.account_id AND t.merchant_id = m.id AND m.confirmed_payer
          AND NOT t.override AND t.category = 'income' AND t.source = 'user'
          AND (t.amount_cents < 0 OR lower(trim(t.description)) LIKE 'refund %')
    """)


def downgrade() -> None:
    raise NotImplementedError
