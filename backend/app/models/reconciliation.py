from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Column, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow


class Reconciliation(SQLModel, table=True):
    """TXN-4b (v3.1) — a statement close: the proof that, on `statement_date`,
    the reconciled rows of `account_id` summed to the balance printed on the
    statement. Provenance for one-shot undo, like `import_batch_id`.

    A row is created only when the difference is exactly zero — it is a proof,
    not a draft. `statement_date` is strictly increasing per account (service
    guard); undo is latest-only, since reopening an older close would silently
    change the arithmetic of every close after it.
    """

    __tablename__ = "reconciliations"
    __table_args__ = (
        UniqueConstraint(
            "account_id", "statement_date", name="uq_reconciliations_account_statement_date"
        ),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False, index=True)
    account_id: UUID = Field(foreign_key="accounts.id", nullable=False)
    statement_date: date
    #: centimes; the ending balance printed on the statement.
    statement_balance: int = Field(sa_column=Column(BigInteger, nullable=False))
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
