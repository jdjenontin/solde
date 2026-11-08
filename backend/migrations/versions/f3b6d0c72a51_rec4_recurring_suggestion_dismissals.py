"""REC-4: recurring_suggestion_dismissals

Revision ID: f3b6d0c72a51
Revises: e5c3a9f10b47
Create Date: 2026-08-26 09:00:00.000000

Detection itself needs no schema — it is mined from `transactions` on demand.
The one thing it cannot derive is the user's "no": this table is that memory.

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f3b6d0c72a51"
down_revision: str | Sequence[str] | None = "e5c3a9f10b47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "recurring_suggestion_dismissals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("signature", sa.Text(), nullable=False),
        sa.Column(
            "dismissed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        # Dismissing twice is the same "no", not two of them — and the unique
        # index is what lets the endpoint be idempotent.
        sa.UniqueConstraint(
            "user_id", "signature", name="uq_recurring_dismissals_user_signature"
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("recurring_suggestion_dismissals")
