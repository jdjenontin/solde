from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class LoanDetailsWrite(BaseModel):
    """ACC-8 — `PUT /accounts/{id}/loan`. `interest_rate` is an annual
    percentage (`4.5`), carried as Decimal; `monthly_payment` is the full
    échéance in centimes."""

    lender: str | None = None
    interest_rate: Decimal = Field(ge=0, le=100, decimal_places=3)
    term_months: int | None = Field(default=None, ge=1)
    monthly_payment: int = Field(gt=0)
    start_date: date
    #: Centimes borrowed. Omitted: the account's opening balance.
    original_principal: int | None = Field(default=None, gt=0)

    @field_validator("interest_rate")
    @classmethod
    def _three_decimals(cls, value: Decimal) -> Decimal:
        # Normalise to the column's scale so a `4.5` reads back as `4.500`
        # whether it came from the request or from the database.
        return value.quantize(Decimal("0.001"))


class LoanPayment(BaseModel):
    date: date
    payment: int
    principal: int
    interest: int
    balance_after: int


class LoanRead(BaseModel):
    """The terms **and** the projection derived from them, from the
    valuation-corrected current balance. Nothing below is stored."""

    account_id: UUID
    lender: str | None
    interest_rate: Decimal
    term_months: int | None
    monthly_payment: int
    start_date: date
    updated_at: datetime
    #: What was borrowed — the stored figure, else the account's opening balance.
    original_principal: int
    outstanding: int
    payoff_date: date | None
    remaining_interest: int
    payments_remaining: int
    schedule: list[LoanPayment]


class PayoffStrategy(StrEnum):
    SNOWBALL = "snowball"
    AVALANCHE = "avalanche"


class DebtPayoffLoan(BaseModel):
    account_id: UUID
    name: str
    outstanding: int
    interest_rate: Decimal
    monthly_payment: int
    #: 1 = the loan the strategy attacks first.
    order: int
    payoff_date: date
    interest_total: int


class DebtPayoffTotals(BaseModel):
    strategy: PayoffStrategy | None
    extra: int
    payoff_date: date | None
    interest_total: int


class DebtPayoffRead(BaseModel):
    """GOAL-8 — every LOAN with terms, under `strategy` with `extra` centimes
    a month on top; `comparison` holds both strategies with that extra and
    the no-extra baseline, so the client can show what the extra saves."""

    strategy: PayoffStrategy
    extra: int
    principal_total: int
    loans: list[DebtPayoffLoan]
    comparison: list[DebtPayoffTotals]
