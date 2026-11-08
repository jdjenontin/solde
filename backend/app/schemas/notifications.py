from datetime import date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class NotificationKind(StrEnum):
    """The insight kinds, plus the two signals that aren't insights. The
    client keys its French copy off this, as it does for insights."""

    SPENDING_UP = "SPENDING_UP"
    SPENDING_DOWN = "SPENDING_DOWN"
    OVERSPENT = "OVERSPENT"
    LOW_BALANCE_AHEAD = "LOW_BALANCE_AHEAD"
    PRICE_INCREASE = "PRICE_INCREASE"
    NEW_RECURRING = "NEW_RECURRING"
    #: A prompt-to-confirm schedule occurrence due within `bill_due_days`.
    BILL_DUE = "BILL_DUE"
    #: A goal whose progress reached its target.
    GOAL_REACHED = "GOAL_REACHED"


class NotificationRead(BaseModel):
    id: UUID
    kind: NotificationKind
    subject_key: str
    period: date
    #: Figures only: the insight / bill / goal it was made from.
    payload: dict[str, Any]
    created_at: datetime
    read_at: datetime | None


class NotificationsRead(BaseModel):
    unread_count: int
    notifications: list[NotificationRead]


class NotificationPreferences(BaseModel):
    """Which kinds to generate, and how far ahead a bill counts as due."""

    disabled_kinds: list[NotificationKind] = Field(default_factory=list)
    bill_due_days: int = Field(default=3, ge=0, le=30)
