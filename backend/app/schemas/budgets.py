from uuid import UUID

from pydantic import BaseModel, Field


class BudgetCategoryRead(BaseModel):
    """`assigned`/`activity`/`available` are the category's *own* envelope
    figures — the ones the conservation identity sums over. The `rollup_*`
    trio adds the direct children on top (own + Σ children), so a group row
    reflects its subtree; for a leaf the two are identical. Rollups are a
    display convenience: summing them across every row would double-count."""

    category_id: UUID
    name: str
    parent_id: UUID | None
    assigned: int
    activity: int
    available: int
    rollup_assigned: int
    rollup_activity: int
    rollup_available: int
    rollover_enabled: bool


class BudgetMonthRead(BaseModel):
    month: str
    ready_to_assign: int
    total_assigned: int
    total_activity: int
    total_available: int
    categories: list[BudgetCategoryRead]


class AllocationSet(BaseModel):
    assigned_amount: int


class BudgetMoveRequest(BaseModel):
    from_category_id: UUID
    to_category_id: UUID
    amount: int = Field(gt=0)


class EnvelopeMonth(BaseModel):
    month: str
    assigned: int
    activity: int
    available: int


class EnvelopeHistoryRead(BaseModel):
    """The envelope detail panel: the completed months before `month`, their
    average activity, and what assigning that average would mean."""

    category_id: UUID
    month: str
    history: list[EnvelopeMonth]
    #: Mean of `activity` over `history` (signed: spending is negative).
    average_activity: int
    #: `-average_activity` when it is spending, else 0 — "assign what you
    #: usually spend".
    suggested_assigned: int
