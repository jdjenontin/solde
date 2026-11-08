from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.transactions import TransactionFilters


def _validated(filters: dict[str, Any]) -> dict[str, Any]:
    """Validated against the register's own filter model, unknown keys refused
    — a saved search that silently dropped a filter would show the wrong rows."""
    unknown = set(filters) - set(TransactionFilters.model_fields)
    if unknown:
        raise ValueError(f"Unknown filter(s): {', '.join(sorted(unknown))}.")
    return TransactionFilters.model_validate(filters).model_dump(mode="json", exclude_none=True)


class SavedSearchCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    filters: dict[str, Any]
    sort_order: int = 0

    _check_filters = field_validator("filters")(_validated)


class SavedSearchUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    filters: dict[str, Any] | None = None
    sort_order: int | None = None

    @field_validator("filters")
    @classmethod
    def _check_filters(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if value is None else _validated(value)


class SavedSearchRead(BaseModel):
    id: UUID
    name: str
    #: Exactly the `GET /transactions` query params to send.
    filters: dict[str, Any]
    sort_order: int
    created_at: datetime
