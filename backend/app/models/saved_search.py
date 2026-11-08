from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Column, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow


class SavedSearch(SQLModel, table=True):
    """SEARCH-2 (v3.2) — a named `/transactions` filter set. `filters` holds
    the query params, validated against the same schema at write time."""

    __tablename__ = "saved_searches"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_saved_searches_user_name"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False, index=True)
    name: str
    filters: dict[str, Any] = Field(sa_column=Column(JSONB, nullable=False))
    sort_order: int = Field(default=0)
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
