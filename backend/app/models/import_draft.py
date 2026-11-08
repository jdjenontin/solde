from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Column
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow


class ImportDraft(SQLModel, table=True):
    """An import preview awaiting the user's confirm — transient, TTL'd
    (`services/imports.DRAFT_TTL`), never ledger data: nothing reaches
    `transactions` until the commit, which deletes the draft in the same unit
    of work. In the database rather than process memory so the preview and
    the commit may land on different instances (FastAPI Cloud autoscales and
    scales to zero)."""

    __tablename__ = "import_drafts"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False, index=True)
    account_id: UUID = Field(foreign_key="accounts.id", nullable=False)
    #: 'OFX' | 'CSV'
    format: str
    #: The classified rows, as `services.import_dedup.ClassifiedRow` JSON.
    rows: list[dict[str, Any]] = Field(sa_column=Column(JSONB, nullable=False))
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
