from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import CategoryType


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1)
    type: CategoryType
    parent_id: UUID | None = None
    rollover_enabled: bool = False
    exclude_from_budget: bool = False
    icon: str | None = None
    color: str | None = None
    sort_order: int = 0


class CategoryUpdate(BaseModel):
    """PATCH semantics: only fields present in the request body are applied
    (`model_dump(exclude_unset=True)` in the service), so `parent_id: None`
    (reparent to top-level) is distinguishable from an omitted `parent_id`."""

    name: str | None = None
    parent_id: UUID | None = None
    rollover_enabled: bool | None = None
    exclude_from_budget: bool | None = None
    icon: str | None = None
    color: str | None = None
    sort_order: int | None = None
    #: `true` archives the category (hidden from pickers, history kept).
    is_archived: bool | None = None


class CategoryRead(BaseModel):
    id: UUID
    parent_id: UUID | None
    name: str
    type: CategoryType
    rollover_enabled: bool
    exclude_from_budget: bool
    #: ACC-6: 'ADJUSTMENT' for the category Solde manages (locked in the UI); NULL otherwise.
    system_kind: str | None = None
    icon: str | None
    color: str | None
    sort_order: int
    is_archived: bool
    created_at: datetime
    updated_at: datetime


class CategoryMerge(BaseModel):
    source_category_ids: list[UUID] = Field(min_length=1)


class CategoryMergeResult(BaseModel):
    category: CategoryRead
    merged_category_ids: list[UUID]
    transactions_moved: int


class CategoryReorder(BaseModel):
    """The new order of (some of) the user's categories: `sort_order` becomes
    each id's position. Ids not listed keep theirs."""

    ids: list[UUID] = Field(min_length=1)
