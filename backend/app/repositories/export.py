"""DATA-1 — read-only, user-scoped dumps of every table the user owns.

Table-driven from the SQLModel metadata, so a new table is exported the day
it lands: every table with a `user_id` is filtered on it; `transaction_splits`
and `transaction_tags` carry no `user_id` of their own, so they are scoped
through a join on `transactions.user_id` — never by transaction id list,
which would be unbounded.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlmodel import Session, SQLModel

import app.models  # noqa: F401 — registers every table on the metadata

#: `user_id` is implied by the export itself; the password hash never leaves.
_EXCLUDED_COLUMNS = frozenset({"user_id", "password_hash"})
#: State derived or transient, not the user's data: an unconfirmed import
#: preview, notifications (recomputed from the ledger). Attachment *bytes*
#: aren't in a per-user table either — `pg_dump` is what backs receipts up.
_EXCLUDED_TABLES = frozenset({"import_drafts", "notifications"})


class ExportRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def tables(self, user_id: UUID) -> dict[str, tuple[list[str], list[dict[str, Any]]]]:
        """`{table: (column names, rows)}` in foreign-key order (parents first,
        so a restore can replay it top to bottom), each table ordered by its
        primary key."""
        transactions = SQLModel.metadata.tables["transactions"]
        result: dict[str, tuple[list[str], list[dict[str, Any]]]] = {}
        for table in SQLModel.metadata.sorted_tables:
            if table.name in _EXCLUDED_TABLES:
                continue
            columns = [c for c in table.columns if c.name not in _EXCLUDED_COLUMNS]
            stmt = select(*columns).order_by(*table.primary_key.columns)
            if table.name == "users":
                stmt = stmt.where(table.c.id == user_id)
            elif "user_id" in table.c:
                stmt = stmt.where(table.c.user_id == user_id)
            elif "transaction_id" in table.c:
                stmt = stmt.select_from(
                    table.join(transactions, transactions.c.id == table.c.transaction_id)
                ).where(transactions.c.user_id == user_id)
            else:
                continue
            rows = [dict(row._mapping) for row in self.session.exec(stmt)]
            result[table.name] = ([c.name for c in columns], rows)
        return result
