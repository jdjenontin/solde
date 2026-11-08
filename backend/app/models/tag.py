from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Column, ForeignKey, UniqueConstraint, Uuid
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow


class Tag(SQLModel, table=True):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_tags_user_name"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False, index=True)
    name: str
    color: str | None = None
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())


class TransactionTag(SQLModel, table=True):
    __tablename__ = "transaction_tags"

    transaction_id: UUID = Field(
        sa_column=Column(
            Uuid, ForeignKey("transactions.id", ondelete="CASCADE"), primary_key=True
        )
    )
    tag_id: UUID = Field(
        sa_column=Column(
            Uuid, ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True, index=True
        )
    )
