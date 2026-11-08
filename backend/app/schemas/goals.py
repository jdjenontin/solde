from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.models.enums import GoalStatus


class GoalCreate(BaseModel):
    """Doc §9: a goal "links an existing category or creates one" — exactly
    one of `category_id` / `name` must be given."""

    category_id: UUID | None = None
    name: str | None = Field(default=None, min_length=1)
    target_amount: int = Field(gt=0)
    target_date: date | None = None

    @model_validator(mode="after")
    def _exactly_one_of_category_or_name(self) -> GoalCreate:
        if (self.category_id is None) == (self.name is None):
            raise ValueError("Provide exactly one of category_id or name.")
        return self


class GoalUpdate(BaseModel):
    target_amount: int | None = Field(default=None, gt=0)
    target_date: date | None = None
    status: GoalStatus | None = None


class GoalRead(BaseModel):
    id: UUID
    name: str
    category_id: UUID
    target_amount: int
    target_date: date | None
    status: GoalStatus
    progress: int
    percent: float
    created_at: datetime
    updated_at: datetime
