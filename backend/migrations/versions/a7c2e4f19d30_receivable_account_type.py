"""RECEIVABLE account type

Revision ID: a7c2e4f19d30
Revises: d0f4b6a2c534
Create Date: 2026-10-25 10:00:00.000000

A receivable is money someone owes the user. It counts toward net worth like
any account; the Comptes page also shows "Argent réel", net worth minus the
receivables. Postgres can add an enum value in place but not drop one, so the
downgrade folds receivables back into OTHER and rebuilds the type.

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a7c2e4f19d30"
down_revision: str | Sequence[str] | None = "d0f4b6a2c534"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("ALTER TYPE account_type ADD VALUE IF NOT EXISTS 'RECEIVABLE' BEFORE 'OTHER'")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("UPDATE accounts SET type = 'OTHER' WHERE type = 'RECEIVABLE'")
    op.execute("ALTER TYPE account_type RENAME TO account_type_old")
    op.execute(
        "CREATE TYPE account_type AS ENUM "
        "('CASH', 'CHECKING', 'SAVINGS', 'CREDIT_CARD', 'LOAN', 'INVESTMENT', 'OTHER')"
    )
    op.execute(
        "ALTER TABLE accounts ALTER COLUMN type TYPE account_type USING type::text::account_type"
    )
    op.execute("DROP TYPE account_type_old")
