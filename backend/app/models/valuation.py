from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Column, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow


class AccountValuation(SQLModel, table=True):
    """ACC-7 (v3.1) — a user-recorded fact about an account the ledger can't
    see inside: "the broker said 12 345,67 € on the 30th". Not a stored
    balance — the balance is still derived, from the latest valuation on or
    before the date plus the ledger after it; delete the fact and the
    derivation falls back to the previous one or to `opening_balance`.

    Refused on `on_budget` accounts (their balances feed the conservation
    identity, whose inputs must stay `opening + Σ`). Sign follows the account:
    a liability's valuation is the outstanding capital as a negative.
    """

    __tablename__ = "account_valuations"
    __table_args__ = (
        UniqueConstraint("account_id", "date", name="uq_account_valuations_account_date"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False, index=True)
    account_id: UUID = Field(foreign_key="accounts.id", nullable=False)
    date: date
    #: signed centimes; market value (assets) or outstanding capital ≤ 0 (liabilities).
    value: int = Field(sa_column=Column(BigInteger, nullable=False))
    note: str | None = None
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
