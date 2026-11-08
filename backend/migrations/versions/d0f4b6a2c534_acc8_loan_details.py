"""ACC-8: loan_details

Revision ID: d0f4b6a2c534
Revises: c9e3a5f1b423
Create Date: 2026-09-13 10:03:00.000000

Loan terms, one row per LOAN account (the account id is the primary key).
Everything derived from them — schedule, payoff date, remaining interest —
is computed, never stored. `interest_rate` is NUMERIC(6,3): an annual
percentage, the one non-integer money-adjacent column; Decimal in code.

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d0f4b6a2c534"
down_revision: str | Sequence[str] | None = "c9e3a5f1b423"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "loan_details",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("lender", sa.String(), nullable=True),
        sa.Column("interest_rate", sa.Numeric(precision=6, scale=3), nullable=False),
        sa.Column("term_months", sa.Integer(), nullable=True),
        sa.Column("monthly_payment", sa.BigInteger(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("account_id"),
    )
    op.create_index("ix_loan_details_user_id", "loan_details", ["user_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_loan_details_user_id", table_name="loan_details")
    op.drop_table("loan_details")
