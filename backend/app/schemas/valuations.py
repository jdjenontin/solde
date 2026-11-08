from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel


class ValuationCreate(BaseModel):
    """ACC-7 — `POST /accounts/{id}/valuations`; upserts on `(account, date)`.
    `value` is signed centimes and must follow the account's sign: an asset's
    market value ≥ 0, a liability's outstanding capital ≤ 0."""

    date: date
    value: int
    note: str | None = None


class ValuationRead(BaseModel):
    id: UUID
    account_id: UUID
    date: date
    value: int
    note: str | None
    created_at: datetime
