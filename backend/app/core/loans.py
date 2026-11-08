"""ACC-8 — loan amortisation, pure arithmetic (no DB, no I/O).

Standard French amortisation with a constant échéance: each month the
interest is `round(balance × r)` with `r = annual_rate / 12 / 100`, the
principal is the rest of the payment, and the last payment is truncated to
what is left. `Decimal` lives only inside this module; every figure that
leaves it is `int` centimes.

Nothing here is stored. A valuation on the loan account resets the starting
balance, which is how interest drift (rate changes, early repayments, the
gap between what the bank counted and what we did) is absorbed without
modelling accruals.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

#: Guard against a payment that never amortises (or a runaway loop on a rate
#: typo): no consumer loan runs longer than this.
MAX_PAYMENTS = 1200


class LoanNeverAmortisesError(ValueError):
    """The monthly payment does not exceed the first month's interest."""


@dataclass(frozen=True)
class Payment:
    date: date
    payment: int
    principal: int
    interest: int
    balance_after: int


@dataclass(frozen=True)
class Projection:
    outstanding: int
    payoff_date: date | None
    remaining_interest: int
    payments_remaining: int
    schedule: list[Payment]


def monthly_rate(annual_rate_percent: Decimal) -> Decimal:
    return Decimal(annual_rate_percent) / Decimal(12) / Decimal(100)


def monthly_interest(balance: int, rate: Decimal) -> int:
    """Interest for one month on `balance` centimes, rounded half-up to the
    centime — the convention banks print on a tableau d'amortissement."""
    return int((Decimal(balance) * rate).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def add_months(start: date, months: int) -> date:
    """`start` shifted by `months`, clamped to the target month's last day
    (a 31st becomes the 30th/28th/29th, never the 1st of the next month)."""
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    last_day = (date(year + (month == 12), month % 12 + 1, 1) - date(year, month, 1)).days
    return date(year, month, min(start.day, last_day))


def next_payment_date(start_date: date, today: date) -> date:
    """The first payment date on or after `today`, walking monthly from the
    loan's start date — keeps the schedule on the bank's échéance day."""
    if start_date >= today:
        return start_date
    months = (today.year - start_date.year) * 12 + (today.month - start_date.month)
    candidate = add_months(start_date, months)
    if candidate < today:
        candidate = add_months(start_date, months + 1)
    return candidate


def amortisation(
    *,
    outstanding: int,
    annual_rate_percent: Decimal,
    monthly_payment: int,
    first_payment_date: date,
) -> Projection:
    """Project the remaining schedule from `outstanding` (centimes, ≥ 0)."""
    if outstanding <= 0:
        return Projection(0, None, 0, 0, [])
    if monthly_payment <= 0:
        raise LoanNeverAmortisesError("The monthly payment must be positive.")

    rate = monthly_rate(annual_rate_percent)
    balance = outstanding
    schedule: list[Payment] = []
    while balance > 0:
        interest = monthly_interest(balance, rate)
        if monthly_payment <= interest:
            raise LoanNeverAmortisesError(
                "The monthly payment does not even cover the interest — the loan never ends."
            )
        if len(schedule) >= MAX_PAYMENTS:
            raise LoanNeverAmortisesError("The schedule exceeds 100 years.")
        principal = min(monthly_payment - interest, balance)
        balance -= principal
        schedule.append(
            Payment(
                date=add_months(first_payment_date, len(schedule)),
                payment=principal + interest,  # the last one is truncated
                principal=principal,
                interest=interest,
                balance_after=balance,
            )
        )

    return Projection(
        outstanding=outstanding,
        payoff_date=schedule[-1].date,
        remaining_interest=sum(p.interest for p in schedule),
        payments_remaining=len(schedule),
        schedule=schedule,
    )


# ── GOAL-8: debt payoff ─────────────────────────────────────────────────


@dataclass(frozen=True)
class Debt:
    key: str
    outstanding: int
    annual_rate_percent: Decimal
    monthly_payment: int


@dataclass(frozen=True)
class DebtOutcome:
    key: str
    #: How many monthly payments until it is cleared (1 = next échéance).
    payments: int
    interest_total: int
    #: Rank in the strategy's focus order, 1 = attacked first.
    order: int


@dataclass(frozen=True)
class PayoffPlan:
    payments: int
    interest_total: int
    principal_total: int
    debts: list[DebtOutcome]


def focus_order(debts: list[Debt], strategy: str) -> list[Debt]:
    """Snowball: smallest balance first (quick wins). Avalanche: highest rate
    first (least interest). Ties break on the key, so the plan is stable."""
    if strategy == "snowball":
        return sorted(debts, key=lambda d: (d.outstanding, d.key))
    if strategy == "avalanche":
        return sorted(debts, key=lambda d: (-d.annual_rate_percent, d.key))
    raise ValueError(f"Unknown strategy {strategy!r}.")


def payoff_plan(debts: list[Debt], *, strategy: str, extra: int = 0) -> PayoffPlan:
    """Month by month: every loan accrues its interest and pays its own
    échéance; then a pool — `extra` plus the échéances of loans already
    cleared (the roll-over) — goes to the focus loan, and whatever it doesn't
    need to the next. Principal is the same whatever the strategy; only the
    interest and the dates move."""
    if extra < 0:
        raise ValueError("`extra` cannot be negative.")
    ordered = focus_order([d for d in debts if d.outstanding > 0], strategy)
    rates = {d.key: monthly_rate(d.annual_rate_percent) for d in ordered}
    balance = {d.key: d.outstanding for d in ordered}
    interest = dict.fromkeys(balance, 0)
    cleared_at: dict[str, int] = {}

    month = 0
    while len(cleared_at) < len(ordered):
        month += 1
        if month > MAX_PAYMENTS:
            raise LoanNeverAmortisesError("The plan exceeds 100 years.")
        before = sum(balance.values())
        pool = extra + sum(d.monthly_payment for d in ordered if d.key in cleared_at)
        for debt in ordered:
            if debt.key in cleared_at:
                continue
            owed = monthly_interest(balance[debt.key], rates[debt.key])
            interest[debt.key] += owed
            balance[debt.key] += owed
            paid = min(debt.monthly_payment, balance[debt.key])
            balance[debt.key] -= paid
            # A loan cleared by its own échéance frees the unused rest now.
            pool += debt.monthly_payment - paid
        for debt in ordered:
            if pool == 0:
                break
            applied = min(pool, balance[debt.key])
            balance[debt.key] -= applied
            pool -= applied
        for debt in ordered:
            if debt.key not in cleared_at and balance[debt.key] == 0:
                cleared_at[debt.key] = month
        if sum(balance.values()) >= before:
            raise LoanNeverAmortisesError(
                "The payments do not even cover the interest — the debt never ends."
            )

    outcomes = [
        DebtOutcome(key=d.key, payments=cleared_at[d.key], interest_total=interest[d.key], order=i)
        for i, d in enumerate(ordered, start=1)
    ]
    return PayoffPlan(
        payments=max((o.payments for o in outcomes), default=0),
        interest_total=sum(interest.values()),
        principal_total=sum(d.outstanding for d in ordered),
        debts=outcomes,
    )
