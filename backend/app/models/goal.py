from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Column, ForeignKey, Uuid
from sqlalchemy import Enum as SAEnum
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow
from app.models.enums import GoalStatus


class SavingsGoal(SQLModel, table=True):
    __tablename__ = "savings_goals"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False, index=True)
    category_id: UUID = Field(
        sa_column=Column(
            Uuid,
            ForeignKey("categories.id"),
            nullable=False,
            unique=True,
        )
    )
    target_amount: int = Field(sa_column=Column(BigInteger, nullable=False))
    target_date: date | None = None
    status: GoalStatus = Field(
        default=GoalStatus.ACTIVE,
        sa_column=Column(
            SAEnum(GoalStatus, name="goal_status"),
            nullable=False,
            server_default=GoalStatus.ACTIVE.value,
        ),
    )
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
    updated_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
