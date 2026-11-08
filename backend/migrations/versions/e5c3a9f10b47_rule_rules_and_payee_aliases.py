"""RULE: rules + payee_aliases

Revision ID: e5c3a9f10b47
Revises: d2b81f4c60ae
Create Date: 2026-08-16 09:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e5c3a9f10b47"
down_revision: str | Sequence[str] | None = "d2b81f4c60ae"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("conditions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("actions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rules_user_id_priority", "rules", ["user_id", "priority"])

    op.create_table(
        "payee_aliases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("payee_id", sa.Uuid(), nullable=False),
        sa.Column("pattern", sa.Text(), nullable=False),
        sa.Column("match_type", sa.Text(), nullable=False, server_default="CONTAINS"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        # A payee's aliases go with it when it is merged away, so the merge
        # path doesn't have to remember to clean them up by hand.
        sa.ForeignKeyConstraint(["payee_id"], ["payees.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        # One pattern can only mean one payee, or import would have to guess.
        sa.UniqueConstraint("user_id", "pattern", name="uq_payee_aliases_user_pattern"),
    )
    op.create_index("ix_payee_aliases_user_id_pattern", "payee_aliases", ["user_id", "pattern"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_payee_aliases_user_id_pattern", table_name="payee_aliases")
    op.drop_table("payee_aliases")
    op.drop_index("ix_rules_user_id_priority", table_name="rules")
    op.drop_table("rules")
