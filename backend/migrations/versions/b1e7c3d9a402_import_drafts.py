"""import_drafts: import previews move out of process memory

Revision ID: b1e7c3d9a402
Revises: a7c2e4f19d30
Create Date: 2026-10-27 09:00:00.000000

A preview used to live in a per-process dict, which only works with one
long-lived process. FastAPI Cloud autoscales and scales to zero, so the
preview and the commit can land on different instances — the draft has to be
shared. Still transient: rows expire after the draft TTL and the commit
deletes its draft.

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b1e7c3d9a402"
down_revision: str | Sequence[str] | None = "a7c2e4f19d30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "import_drafts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("format", sa.String(), nullable=False),
        sa.Column("rows", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_import_drafts_user_id", "import_drafts", ["user_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_import_drafts_user_id", table_name="import_drafts")
    op.drop_table("import_drafts")
