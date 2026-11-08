from datetime import date as date_type
from uuid import UUID

from pydantic import BaseModel, Field


class TransferCreate(BaseModel):
    from_account_id: UUID
    to_account_id: UUID
    amount: int = Field(gt=0)
    date: date_type
    note: str | None = None


class TransferUpdate(BaseModel):
    """Both legs move together: the amount, date and note land on each, and
    either account can be swapped as long as the two stay different."""

    from_account_id: UUID | None = None
    to_account_id: UUID | None = None
    amount: int | None = Field(default=None, gt=0)
    date: date_type | None = None
    note: str | None = None


class TransferRead(BaseModel):
    transfer_group_id: UUID
    from_account_id: UUID
    to_account_id: UUID
    amount: int
    date: date_type
    note: str | None
    from_transaction_id: UUID
    to_transaction_id: UUID
    # A reconciled leg freezes the pair: no edit, no delete.
    locked: bool
