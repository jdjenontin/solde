from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Column
from sqlalchemy import Enum as SAEnum
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow
from app.models.enums import AccountType


class Account(SQLModel, table=True):
    __tablename__ = "accounts"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False, index=True)
    name: str
    type: AccountType = Field(
        sa_column=Column(SAEnum(AccountType, name="account_type"), nullable=False)
    )
    account_number: str | None = None
    currency: str = Field(default="EUR")
    opening_balance: int = Field(
        default=0, sa_column=Column(BigInteger, nullable=False, server_default="0")
    )
    opening_date: date
    is_liability: bool = Field(default=False)
    on_budget: bool = Field(default=True)
    is_active: bool = Field(default=True)
    description: str | None = None
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
    updated_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
