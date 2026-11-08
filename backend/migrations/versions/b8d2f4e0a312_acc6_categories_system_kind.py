"""ACC-6: categories.system_kind

Revision ID: b8d2f4e0a312
Revises: a7c1e3d9f201
Create Date: 2026-09-13 10:01:00.000000

The per-user system category that carries balance adjustments. Plain text
rather than a Postgres enum so a future kind is a code change, not an enum
migration. Nothing is backfilled: the ADJUSTMENT category is created lazily
on first use, and the partial unique index is what makes that race-safe.

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b8d2f4e0a312"
down_revision: str | Sequence[str] | None = "a7c1e3d9f201"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("categories", sa.Column("system_kind", sa.String(), nullable=True))
    op.create_index(
        "uq_categories_user_id_system_kind",
        "categories",
        ["user_id", "system_kind"],
        unique=True,
        postgresql_where=sa.text("system_kind IS NOT NULL"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("uq_categories_user_id_system_kind", table_name="categories")
    op.drop_column("categories", "system_kind")
