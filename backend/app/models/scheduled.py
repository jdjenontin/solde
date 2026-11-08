from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Column, ForeignKey, Index, UniqueConstraint, Uuid
from sqlalchemy import Enum as SAEnum
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow
from app.models.enums import TransactionType


class ScheduledTransaction(SQLModel, table=True):
    """REC-1 — a transaction template plus an RFC 5545 recurrence.

    Occurrences are **not** stored until they are posted: a prompt-to-confirm
    schedule that materialised pending rows would move account balances before
    the user agreed to them. Upcoming occurrences are computed from `rrule`
    on demand (`/schedules/upcoming`); the ledger only ever gains a row through
    `schedules.post_occurrence`, which both the manual confirm and the
    `auto_post` job go through.
    """

    __tablename__ = "scheduled_transactions"
    __table_args__ = (
        Index("ix_scheduled_transactions_user_id_next_due_date", "user_id", "next_due_date"),
        Index("ix_scheduled_transactions_user_id_is_active", "user_id", "is_active"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False)
    account_id: UUID = Field(foreign_key="accounts.id", nullable=False)
    amount: int = Field(sa_column=Column(BigInteger, nullable=False))
    type: TransactionType = Field(
        sa_column=Column(SAEnum(TransactionType, name="transaction_type"), nullable=False)
    )
    category_id: UUID | None = Field(default=None, foreign_key="categories.id")
    payee_id: UUID | None = Field(default=None, foreign_key="payees.id")
    description: str | None = None

    rrule: str
    dtstart: date
    #: Cached next occurrence. NULL = the recurrence is exhausted (UNTIL/COUNT
    #: reached); it is *not* how a schedule is paused — that's `is_active`.
    next_due_date: date | None = Field(default=None)
    auto_post: bool = Field(default=False)
    is_active: bool = Field(default=True)
    last_run_date: date | None = Field(default=None)

    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
    updated_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())


class ScheduledOccurrenceSkip(SQLModel, table=True):
    """REC-6 — "this one won't happen": one occurrence of a schedule, set aside.

    Occurrences are computed, so there is no row to delete; this is the
    record that removes one. The usual case is a bill the bank import already
    brought in. Left in place, the computed occurrence would count the same
    money a second time (upcoming impact, forecast, the bill-due nudge), and
    an `auto_post` schedule would post a duplicate. A skipped occurrence is
    never posted: restore it first.
    """

    __tablename__ = "scheduled_occurrence_skips"
    __table_args__ = (
        UniqueConstraint("scheduled_id", "date", name="uq_scheduled_skips_schedule_date"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False)
    scheduled_id: UUID = Field(
        sa_column=Column(
            Uuid, ForeignKey("scheduled_transactions.id", ondelete="CASCADE"), nullable=False
        )
    )
    date: date
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())


class RecurringSuggestionDismissal(SQLModel, table=True):
    """REC-4 — "stop suggesting this one".

    Detection is derived from the ledger, so it has no memory of its own: the
    same pattern is re-found on every request, and without this table a
    suggestion the user rejected would come back for ever. `signature` is the
    detector's own group key (a hash of the payee id, or of the normalised
    description when there is no payee) so a dismissal survives new charges
    landing in the same series — which is exactly the case that would otherwise
    resurrect it.
    """

    __tablename__ = "recurring_suggestion_dismissals"
    __table_args__ = (
        UniqueConstraint("user_id", "signature", name="uq_recurring_dismissals_user_signature"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False)
    signature: str
    dismissed_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
