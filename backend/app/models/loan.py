from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import BigInteger, Column, Numeric
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow


class LoanDetails(SQLModel, table=True):
    """ACC-8 (v3.1) — the terms of a `LOAN` account, one row per account.
    Everything derived from them (amortisation schedule, payoff date,
    remaining interest) is computed in `core/loans.py`, never stored.

    `interest_rate` is the one non-integer money-adjacent column: an annual
    percentage (4.500) held as `Decimal` in code — never a float. The
    `monthly_payment` is the full échéance (principal + interest), centimes.
    """

    __tablename__ = "loan_details"

    account_id: UUID = Field(foreign_key="accounts.id", primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False, index=True)
    lender: str | None = None
    interest_rate: Decimal = Field(sa_column=Column(Numeric(6, 3), nullable=False))
    term_months: int | None = None
    monthly_payment: int = Field(sa_column=Column(BigInteger, nullable=False))
    #: Centimes borrowed, positive — what "44 % repaid" is measured against.
    #: NULL means "the account's opening balance", the usual way a loan is set up.
    original_principal: int | None = Field(
        default=None, sa_column=Column(BigInteger, nullable=True)
    )
    start_date: date
    updated_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
