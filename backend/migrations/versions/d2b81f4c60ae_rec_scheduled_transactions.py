"""REC: scheduled_transactions + transactions.scheduled_id

Revision ID: d2b81f4c60ae
Revises: c14a7e0b91d2
Create Date: 2026-08-15 11:40:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d2b81f4c60ae"
down_revision: str | Sequence[str] | None = "c14a7e0b91d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "scheduled_transactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        # Reuses the existing `transaction_type` enum rather than creating a
        # parallel one — `create_type=False` stops Alembic from re-emitting it.
        sa.Column(
            "type",
            postgresql.ENUM(
                "INCOME", "EXPENSE", "TRANSFER", name="transaction_type", create_type=False
            ),
            nullable=False,
        ),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("payee_id", sa.Uuid(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("rrule", sa.Text(), nullable=False),
        sa.Column("dtstart", sa.Date(), nullable=False),
        sa.Column("next_due_date", sa.Date(), nullable=True),
        sa.Column("auto_post", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_run_date", sa.Date(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"]),
        sa.ForeignKeyConstraint(["payee_id"], ["payees.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_scheduled_transactions_user_id_next_due_date",
        "scheduled_transactions",
        ["user_id", "next_due_date"],
    )
    op.create_index(
        "ix_scheduled_transactions_user_id_is_active",
        "scheduled_transactions",
        ["user_id", "is_active"],
    )

    op.add_column("transactions", sa.Column("scheduled_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_transactions_scheduled_id",
        "transactions",
        "scheduled_transactions",
        ["scheduled_id"],
        ["id"],
    )
    # REC-2's idempotency guarantee, enforced by the database rather than by a
    # check-then-insert that two concurrent posts could both pass.
    op.create_index(
        "uq_transactions_scheduled_id_date",
        "transactions",
        ["scheduled_id", "date"],
        unique=True,
        postgresql_where=sa.text("scheduled_id IS NOT NULL"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("uq_transactions_scheduled_id_date", table_name="transactions")
    op.drop_constraint("fk_transactions_scheduled_id", "transactions", type_="foreignkey")
    op.drop_column("transactions", "scheduled_id")
    op.drop_index(
        "ix_scheduled_transactions_user_id_is_active", table_name="scheduled_transactions"
    )
    op.drop_index(
        "ix_scheduled_transactions_user_id_next_due_date", table_name="scheduled_transactions"
    )
    op.drop_table("scheduled_transactions")
