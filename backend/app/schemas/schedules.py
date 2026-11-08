from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import TransactionType


class ScheduleCreate(BaseModel):
    account_id: UUID
    amount: int
    type: TransactionType
    rrule: str = Field(min_length=1)
    dtstart: date
    category_id: UUID | None = None
    payee_id: UUID | None = None
    payee_name: str | None = None
    description: str | None = None
    #: REC-2 default is prompt-to-confirm: a schedule never writes to the
    #: ledger on its own unless the user opts in per schedule.
    auto_post: bool = False


class ScheduleUpdate(BaseModel):
    """PATCH semantics (`model_dump(exclude_unset=True)`). Editing `rrule` or
    `dtstart` recomputes `next_due_date`; `is_active=false` pauses without
    deleting, and without losing where the series had got to."""

    account_id: UUID | None = None
    amount: int | None = None
    rrule: str | None = None
    dtstart: date | None = None
    category_id: UUID | None = None
    payee_id: UUID | None = None
    payee_name: str | None = None
    description: str | None = None
    auto_post: bool | None = None
    is_active: bool | None = None


class ScheduleRead(BaseModel):
    id: UUID
    account_id: UUID
    amount: int
    type: TransactionType
    category_id: UUID | None
    payee_id: UUID | None
    description: str | None
    rrule: str
    rrule_label: str
    dtstart: date
    next_due_date: date | None
    auto_post: bool
    is_active: bool
    last_run_date: date | None
    created_at: datetime
    updated_at: datetime


class UpcomingOccurrence(BaseModel):
    """A *computed* occurrence — nothing in the ledger corresponds to it until
    it is posted (`docs/automation.md` §1: no phantom rows)."""

    schedule_id: UUID
    date: date
    account_id: UUID
    amount: int
    type: TransactionType
    category_id: UUID | None
    payee_id: UUID | None
    description: str | None
    auto_post: bool
    #: True when the occurrence's date has already passed and it still hasn't
    #: been posted — the "you owe this" case the bills view leads with.
    is_overdue: bool
    #: True when this occurrence is already in the ledger, so the client can
    #: show it as settled instead of offering a confirm that would 409.
    is_posted: bool
    #: True when the user set this occurrence aside (REC-6) — usually because
    #: an import already brought the money in. Not pending, never posted.
    is_skipped: bool


class AccountImpact(BaseModel):
    account_id: UUID
    current_balance: int
    projected_balance: int


class UpcomingRead(BaseModel):
    """REC-3 — what's due, when, and what it does to each account's balance."""

    until: date
    occurrences: list[UpcomingOccurrence]
    total_income: int
    total_expense: int
    impact: list[AccountImpact]


# --- v2.2 detection (REC-4) ---------------------------------------------------


class RecurringSuggestionRead(BaseModel):
    """REC-4 — a recurrence found in history that has never been declared.

    Everything here is *derived*: no row exists for a suggestion, and accepting
    one means posting the fields below to `POST /schedules` like any other
    schedule. `dtstart` is deliberately the **next** expected occurrence, so a
    schedule created from a suggestion starts in the future instead of
    backfilling months the bank already recorded.
    """

    #: Stable per (type, payee-or-description) — the handle `dismiss` takes,
    #: and what keeps a rejected suggestion rejected as new charges arrive.
    signature: str
    label: str
    type: TransactionType
    account_id: UUID
    category_id: UUID | None
    payee_id: UUID | None
    description: str | None
    #: The most recent amount charged, not an average — it is what will be
    #: charged next, and a mean of a price that changed is a figure nobody was
    #: ever billed.
    amount: int
    amount_varies: bool
    rrule: str
    rrule_label: str
    dtstart: date
    next_expected_date: date
    first_seen: date
    last_seen: date
    occurrences: int
    occurrences_per_year: int
    monthly_cost: int
    #: 0–1: occurrence count, gap regularity and amount stability, weighted.
    confidence: float


class RecurringSuggestionsRead(BaseModel):
    as_of: date
    since: date
    lookback_months: int
    suggestions: list[RecurringSuggestionRead]
