"""REC-6: scheduled_occurrence_skips

Revision ID: d4e8a2c6b913
Revises: c3d9e5f7a1b2
Create Date: 2026-10-27 18:00:00.000000

Occurrences are computed from the RRULE, never stored, so skipping one needs
a record of its own: this table. The usual skip is a bill the bank import
already brought in, which would otherwise be counted (or auto-posted) twice.

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4e8a2c6b913"
down_revision: str | Sequence[str] | None = "c3d9e5f7a1b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "scheduled_occurrence_skips",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("scheduled_id", sa.Uuid(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        # A skip means nothing without its schedule; deleting the template
        # takes its skips with it.
        sa.ForeignKeyConstraint(
            ["scheduled_id"], ["scheduled_transactions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        # Skipping twice is the same skip, and the index (leading on
        # scheduled_id) also serves the per-schedule lookup.
        sa.UniqueConstraint("scheduled_id", "date", name="uq_scheduled_skips_schedule_date"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("scheduled_occurrence_skips")
