from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Column, DateTime, Index, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow


class Notification(SQLModel, table=True):
    """NOTIF-1 (v3.2) — the persisted, dismissable copy of a signal the user
    should see once. The signals themselves stay computed (insights, upcoming
    bills, the forecast, goal progress); a row exists so "read" and "dismissed"
    have somewhere to live. Deduplicated on `(kind, subject_key, period)`: a
    refresh on the 5th and on the 6th yields one card for the month, and a
    dismissal is permanent for that key."""

    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "kind", "subject_key", "period", name="uq_notifications_user_key"
        ),
        Index("ix_notifications_user_id_read_at", "user_id", "read_at"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False)
    #: `NotificationKind` value; text, not a DB enum, so a kind is a code change.
    kind: str
    #: What it is about: a schedule/category/account/goal id or a detection hash.
    subject_key: str
    #: The month (or due date) this instance belongs to — the dedup axis.
    period: date
    #: Figures only; the client writes the French, as /reports/insights does.
    payload: dict[str, Any] = Field(sa_column=Column(JSONB, nullable=False))
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
    read_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    dismissed_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
