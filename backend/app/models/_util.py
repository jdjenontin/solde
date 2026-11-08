from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, text


def utcnow() -> datetime:
    return datetime.now(UTC)


def timestamp_column(*, nullable: bool = False) -> Column:
    """`timestamptz`, matching docs/schema.dbml's `default: now()`."""
    return Column(DateTime(timezone=True), nullable=nullable, server_default=text("now()"))
