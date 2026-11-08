from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import AccountType


class AccountCreate(BaseModel):
    name: str = Field(min_length=1)
    type: AccountType
    currency: str = "EUR"
    opening_balance: int = 0
    opening_date: date
    account_number: str | None = None
    is_liability: bool = False
    on_budget: bool = True
    description: str | None = None


class AccountUpdate(BaseModel):
    name: str | None = None
    type: AccountType | None = None
    currency: str | None = None
    opening_balance: int | None = None
    opening_date: date | None = None
    account_number: str | None = None
    is_liability: bool | None = None
    on_budget: bool | None = None
    description: str | None = None
    #: `false` archives the account; its history stays and still counts.
    is_active: bool | None = None


class AccountRead(BaseModel):
    id: UUID
    name: str
    type: AccountType
    account_number: str | None
    currency: str
    opening_balance: int
    opening_date: date
    is_liability: bool
    on_budget: bool
    is_active: bool
    description: str | None
    balance: int
    cleared_balance: int
    reconciled_balance: int
    #: ACC-7: when set, the balances above start from this valuation.
    latest_valuation_date: date | None = None
    #: When the latest imported row on this account was committed.
    last_imported_at: datetime | None = None
    #: Statement date of the latest reconciliation close.
    last_reconciled_on: date | None = None
    created_at: datetime
    updated_at: datetime


class AccountFlows(BaseModel):
    """What moved an account over `[date_from, date_to]`. For an investment,
    `transfers_in + transfers_out` is the net contribution, and `gain` is the
    part of the balance change no flow explains — what the market did."""

    account_id: UUID
    date_from: date
    date_to: date
    balance_start: int
    balance_end: int
    income: int
    expense: int
    transfers_in: int
    transfers_out: int
    net_contributions: int
    gain: int


class AdjustmentCreate(BaseModel):
    """ACC-6 — a balance adjustment: one CLEARED transaction on the system
    ADJUSTMENT category, INCOME if `amount > 0` else EXPENSE. The reconcile
    screen offers it pre-filled with the statement's difference and date."""

    date: date
    #: Signed centimes. Zero is refused downstream (`validate_amount_sign`, 422).
    amount: int
    note: str | None = None
