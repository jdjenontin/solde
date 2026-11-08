from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Column, Index, UniqueConstraint, text
from sqlalchemy import Enum as SAEnum
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow
from app.models.enums import CategoryType


class Category(SQLModel, table=True):
    __tablename__ = "categories"
    __table_args__ = (
        # ACC-6: at most one category of each system kind per user — what
        # makes lazy creation of the ADJUSTMENT category race-safe.
        Index(
            "uq_categories_user_id_system_kind",
            "user_id",
            "system_kind",
            unique=True,
            postgresql_where=text("system_kind IS NOT NULL"),
        ),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False, index=True)
    parent_id: UUID | None = Field(default=None, foreign_key="categories.id")
    name: str
    type: CategoryType = Field(
        sa_column=Column(SAEnum(CategoryType, name="category_type"), nullable=False)
    )
    rollover_enabled: bool = Field(default=False)
    # CAT-7: kept out of the envelope budget entirely (reimbursements, internal
    # movements). Its transactions still hit account balances, so by the
    # conservation identity that spending flows through Ready-to-Assign — the
    # same way income does. Never assignable while set.
    exclude_from_budget: bool = Field(default=False)
    # ACC-6 (v3.1): NULL for user categories; `CategorySystemKind.ADJUSTMENT`
    # for the one Solde manages. A system category is exempt from the
    # category-type check, cannot be deleted, archived, re-parented, or have
    # exclude_from_budget turned off.
    system_kind: str | None = None
    icon: str | None = None
    color: str | None = None
    sort_order: int = Field(default=0)
    is_archived: bool = Field(default=False)
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
    updated_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())


class CategoryAllocation(SQLModel, table=True):
    __tablename__ = "category_allocations"
    __table_args__ = (UniqueConstraint("category_id", "month", name="uq_category_allocations_category_month"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False, index=True)
    category_id: UUID = Field(foreign_key="categories.id", nullable=False)
    month: date
    assigned_amount: int = Field(
        default=0, sa_column=Column(BigInteger, nullable=False, server_default="0")
    )
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
    updated_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
