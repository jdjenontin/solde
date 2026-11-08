from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Column, text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow
from app.models.enums import UserRole


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    email: str = Field(unique=True, index=True, nullable=False)
    password_hash: str
    display_name: str | None = None
    role: UserRole = Field(
        default=UserRole.MEMBER,
        sa_column=Column(SAEnum(UserRole, name="user_role"), nullable=False),
    )
    base_currency: str = Field(default="EUR")
    locale: str = Field(default="fr-FR")
    is_active: bool = Field(default=True)
    #: NOTIF-1 preferences: `{"disabled_kinds": [...], "bill_due_days": 3}`.
    notification_preferences: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    )
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
    updated_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
