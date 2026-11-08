from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import TransactionStatus, TransactionType


class ReconcileCandidate(BaseModel):
    """A non-reconciled row dated on or before the statement. `suggested` is
    the client's default tick: cleared rows are what the bank has most likely
    already shown; pending ones are listed but unticked."""

    id: UUID
    date: date
    amount: int
    type: TransactionType
    status: TransactionStatus
    description: str | None
    payee_id: UUID | None
    suggested: bool


class ReconcilePreview(BaseModel):
    """`GET /accounts/{id}/reconcile` — read-only arithmetic for the screen.

    `difference = statement_balance − reconciled_balance − suggested_total`;
    the client recomputes it live as ticks change and may only submit at zero.
    """

    statement_date: date
    statement_balance: int
    #: opening + Σ(status = RECONCILED, date ≤ statement_date) — pre-v3.1 rows included.
    reconciled_balance: int
    candidates: list[ReconcileCandidate]
    suggested_total: int
    difference: int
    #: The account's latest close, so the client can refuse an earlier statement date up front.
    latest_statement_date: date | None


class ReconciliationCreate(BaseModel):
    statement_date: date
    statement_balance: int
    transaction_ids: list[UUID] = Field(default_factory=list)


class ReconciliationRead(BaseModel):
    id: UUID
    account_id: UUID
    statement_date: date
    statement_balance: int
    transaction_count: int
    created_at: datetime
