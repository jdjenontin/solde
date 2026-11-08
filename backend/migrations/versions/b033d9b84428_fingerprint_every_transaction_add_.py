"""fingerprint every transaction; add reconcile support

Revision ID: b033d9b84428
Revises: 207939b724cf
Create Date: 2026-07-30 15:27:51.635144

"""
import hashlib
import re
import unicodedata
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'b033d9b84428'
down_revision: str | Sequence[str] | None = '207939b724cf'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Self-contained copy of app.services.import_parsing.normalise/fingerprint's
# logic, frozen here so this backfill stays correct even if that module
# changes later (data migrations shouldn't depend on evolving app code).
_DATE_TOKEN_RE = re.compile(r"\b\d{1,2}[/\-]\d{1,2}(?:[/\-]\d{2,4})?\b")
_DIGIT_RUN_RE = re.compile(r"\b\d{2,}\b")
_WHITESPACE_RE = re.compile(r"\s+")


def _normalise(text: str) -> str:
    stripped = "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    ).upper()
    stripped = _DATE_TOKEN_RE.sub(" ", stripped)
    stripped = _DIGIT_RUN_RE.sub(" ", stripped)
    return _WHITESPACE_RE.sub(" ", stripped).strip()


def _fingerprint(account_id: object, iso_date: str, amount: int, normalised_desc: str) -> str:
    payload = f"{account_id}|{iso_date}|{amount}|{normalised_desc}"
    return hashlib.sha256(payload.encode()).hexdigest()


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column("transactions", "import_fingerprint", new_column_name="fingerprint")
    op.drop_index(op.f("ix_transactions_import_fingerprint"), table_name="transactions")
    op.create_index(op.f("ix_transactions_fingerprint"), "transactions", ["fingerprint"], unique=False)

    # Backfill: manual transactions never had a fingerprint (only import
    # commit set one) — compute it now so hand-entered rows become
    # dedup/reconcile candidates for future imports (transfers excluded,
    # they're never import-matchable).
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, account_id, date, amount, description FROM transactions "
            "WHERE fingerprint IS NULL AND type != 'TRANSFER'"
        )
    ).fetchall()
    for row in rows:
        normalised_desc = _normalise(row.description or "")
        fp = _fingerprint(row.account_id, row.date.isoformat(), row.amount, normalised_desc)
        bind.execute(
            sa.text("UPDATE transactions SET fingerprint = :fp WHERE id = :id"),
            {"fp": fp, "id": row.id},
        )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_transactions_fingerprint"), table_name="transactions")
    op.alter_column("transactions", "fingerprint", new_column_name="import_fingerprint")
    op.create_index(
        op.f("ix_transactions_import_fingerprint"), "transactions", ["import_fingerprint"], unique=False
    )
