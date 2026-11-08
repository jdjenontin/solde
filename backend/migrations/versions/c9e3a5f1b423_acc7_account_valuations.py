"""ACC-7: account_valuations

Revision ID: c9e3a5f1b423
Revises: b8d2f4e0a312
Create Date: 2026-09-13 10:02:00.000000

A valuation is a user-entered fact ("the broker said X on the 30th"), not a
stored balance: the balance is still derived, from the latest valuation on or
before the date plus the ledger after it. Refused on on_budget accounts by
the service, so the conservation identity's inputs stay `opening + Σ`.

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c9e3a5f1b423"
down_revision: str | Sequence[str] | None = "b8d2f4e0a312"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "account_valuations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("value", sa.BigInteger(), nullable=False),
        sa.Column("note", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        # One fact per day per account: POST upserts on this key.
        sa.UniqueConstraint("account_id", "date", name="uq_account_valuations_account_date"),
    )
    op.create_index("ix_account_valuations_user_id", "account_valuations", ["user_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_account_valuations_user_id", table_name="account_valuations")
    op.drop_table("account_valuations")
