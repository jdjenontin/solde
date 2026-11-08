from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Column, ForeignKey, Index, Uuid, text
from sqlalchemy import Enum as SAEnum
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow
from app.models.enums import TransactionStatus, TransactionType


class Transaction(SQLModel, table=True):
    __tablename__ = "transactions"
    __table_args__ = (
        Index("ix_transactions_account_id_date", "account_id", "date"),
        Index("ix_transactions_user_id_date", "user_id", "date"),
        Index(
            "uq_transactions_account_id_external_id",
            "account_id",
            "external_id",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
        ),
        # REC-2: the whole "an occurrence posts at most once" guarantee. Both
        # the manual confirm and the auto_post job stamp (scheduled_id, date),
        # so a double-click, a retried job and a concurrent request all collide
        # here rather than silently duplicating a bill.
        Index(
            "uq_transactions_scheduled_id_date",
            "scheduled_id",
            "date",
            unique=True,
            postgresql_where=text("scheduled_id IS NOT NULL"),
        ),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False)
    account_id: UUID = Field(foreign_key="accounts.id", nullable=False)
    date: date
    amount: int = Field(sa_column=Column(BigInteger, nullable=False))
    type: TransactionType = Field(
        sa_column=Column(SAEnum(TransactionType, name="transaction_type"), nullable=False)
    )
    status: TransactionStatus = Field(
        default=TransactionStatus.CLEARED,
        sa_column=Column(
            SAEnum(TransactionStatus, name="transaction_status"),
            nullable=False,
            server_default=TransactionStatus.CLEARED.value,
        ),
    )

    category_id: UUID | None = Field(default=None, foreign_key="categories.id", index=True)
    is_split: bool = Field(default=False)

    transfer_group_id: UUID | None = Field(default=None, index=True)

    payee_id: UUID | None = Field(default=None, foreign_key="payees.id", index=True)
    description: str | None = None
    note: str | None = None

    original_description: str | None = None
    external_id: str | None = None
    fingerprint: str | None = Field(default=None, index=True)
    import_batch_id: UUID | None = None
    #: REC-2 provenance: the schedule that generated this occurrence, NULL for
    #: an ordinary transaction. Once posted the row is in every other respect a
    #: normal transaction — every ledger invariant applies to it.
    scheduled_id: UUID | None = Field(default=None, foreign_key="scheduled_transactions.id")
    #: TXN-4b provenance: the statement close that locked this row. NULL for
    #: rows reconciled before v3.1 (they still count as reconciled, but were
    #: never a batch) or not yet reconciled.
    reconciliation_id: UUID | None = Field(
        default=None, foreign_key="reconciliations.id", index=True
    )

    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
    updated_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())


class TransactionSplit(SQLModel, table=True):
    __tablename__ = "transaction_splits"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    transaction_id: UUID = Field(
        sa_column=Column(
            Uuid, ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    category_id: UUID = Field(foreign_key="categories.id", nullable=False, index=True)
    amount: int = Field(sa_column=Column(BigInteger, nullable=False))
    note: str | None = None
