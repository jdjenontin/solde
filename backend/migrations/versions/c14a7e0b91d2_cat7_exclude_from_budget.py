"""CAT-7: exclude_from_budget on categories

Revision ID: c14a7e0b91d2
Revises: b033d9b84428
Create Date: 2026-08-15 10:12:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c14a7e0b91d2"
down_revision: str | Sequence[str] | None = "b033d9b84428"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # `server_default` so existing rows get `false` without a backfill pass;
    # it stays on the column (harmless, and keeps raw INSERTs honest).
    op.add_column(
        "categories",
        sa.Column(
            "exclude_from_budget",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("categories", "exclude_from_budget")
