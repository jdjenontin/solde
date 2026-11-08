"""TXN-4b: reconciliations + transactions.reconciliation_id

Revision ID: a7c1e3d9f201
Revises: f3b6d0c72a51
Create Date: 2026-09-13 10:00:00.000000

A statement close is a proof, not a draft: the row exists only once the
reconciled rows summed to the statement's balance. `reconciliation_id` on a
transaction is provenance for one-shot undo, like `import_batch_id`; rows
reconciled before v3.1 keep NULL and still count as reconciled.

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a7c1e3d9f201"
down_revision: str | Sequence[str] | None = "f3b6d0c72a51"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "reconciliations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("statement_date", sa.Date(), nullable=False),
        sa.Column("statement_balance", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        # One close per statement date per account; monotonic ordering of the
        # dates is a service guard, not a constraint.
        sa.UniqueConstraint(
            "account_id", "statement_date", name="uq_reconciliations_account_statement_date"
        ),
    )
    op.create_index("ix_reconciliations_user_id", "reconciliations", ["user_id"])

    op.add_column("transactions", sa.Column("reconciliation_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_transactions_reconciliation_id_reconciliations",
        "transactions",
        "reconciliations",
        ["reconciliation_id"],
        ["id"],
    )
    op.create_index("ix_transactions_reconciliation_id", "transactions", ["reconciliation_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_transactions_reconciliation_id", table_name="transactions")
    op.drop_constraint(
        "fk_transactions_reconciliation_id_reconciliations", "transactions", type_="foreignkey"
    )
    op.drop_column("transactions", "reconciliation_id")
    op.drop_index("ix_reconciliations_user_id", table_name="reconciliations")
    op.drop_table("reconciliations")
