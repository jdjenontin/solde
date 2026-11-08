"""ACC-8 — loan terms and the projection derived from them."""

from uuid import UUID

from sqlmodel import Session

from app.core.errors import UnprocessableError
from app.core.loans import (
    Debt,
    LoanNeverAmortisesError,
    add_months,
    amortisation,
    next_payment_date,
    payoff_plan,
)
from app.models._util import utcnow
from app.models.enums import AccountType
from app.models.loan import LoanDetails
from app.models.user import User
from app.repositories.loans import LoanRepository
from app.schemas.loans import (
    DebtPayoffLoan,
    DebtPayoffRead,
    DebtPayoffTotals,
    LoanDetailsWrite,
    LoanPayment,
    LoanRead,
    PayoffStrategy,
)
from app.services import accounts as accounts_service
from app.services import schedules as schedules_service


def _loan_account(session: Session, user: User, account_id: UUID):
    account = accounts_service.get_account(session, user, account_id)
    if account.type != AccountType.LOAN:
        raise UnprocessableError(
            "Loan details belong to a LOAN account.", details={"field": "account_id"}
        )
    return account


def get_loan(session: Session, user: User, account_id: UUID) -> LoanRead:
    _loan_account(session, user, account_id)
    details = LoanRepository(session).require(user.id, account_id, message="This loan has no details yet.")
    return _project(session, user, details)


def put_loan(session: Session, user: User, account_id: UUID, data: LoanDetailsWrite) -> LoanRead:
    _loan_account(session, user, account_id)
    repo = LoanRepository(session)
    details = repo.get(user.id, account_id)
    if details is None:
        details = LoanDetails(account_id=account_id, user_id=user.id, **data.model_dump())
    else:
        for field, value in data.model_dump().items():
            setattr(details, field, value)
        details.updated_at = utcnow()
    # Refuse terms that never amortise before anything is written — the
    # projection only needs the account balance, not the row.
    _project(session, user, details)
    repo.add(details)
    session.commit()
    session.refresh(details)
    return _project(session, user, details)


def delete_loan(session: Session, user: User, account_id: UUID) -> None:
    _loan_account(session, user, account_id)
    repo = LoanRepository(session)
    details = repo.require(user.id, account_id, message="This loan has no details.")
    repo.delete(details)
    session.commit()


def _project(session: Session, user: User, details: LoanDetails) -> LoanRead:
    """The schedule starts from the *current* balance (valuation-corrected —
    that is how a valuation shortens the remaining schedule) on the next
    échéance day. A liability's balance is ≤ 0; the loan owes its magnitude."""
    account = accounts_service.get_account(session, user, details.account_id)
    balance = accounts_service.balances(session, user, [account])[account.id]["balance"]
    outstanding = max(0, -balance)
    try:
        projection = amortisation(
            outstanding=outstanding,
            annual_rate_percent=details.interest_rate,
            monthly_payment=details.monthly_payment,
            first_payment_date=next_payment_date(details.start_date, schedules_service.today()),
        )
    except LoanNeverAmortisesError as exc:
        raise UnprocessableError(str(exc), details={"field": "monthly_payment"}) from exc

    return LoanRead(
        account_id=details.account_id,
        lender=details.lender,
        interest_rate=details.interest_rate,
        term_months=details.term_months,
        monthly_payment=details.monthly_payment,
        start_date=details.start_date,
        updated_at=details.updated_at,
        original_principal=details.original_principal or max(0, -account.opening_balance),
        outstanding=projection.outstanding,
        payoff_date=projection.payoff_date,
        remaining_interest=projection.remaining_interest,
        payments_remaining=projection.payments_remaining,
        schedule=[
            LoanPayment(
                date=p.date,
                payment=p.payment,
                principal=p.principal,
                interest=p.interest,
                balance_after=p.balance_after,
            )
            for p in projection.schedule
        ],
    )


def debt_payoff(
    session: Session, user: User, *, strategy: PayoffStrategy, extra: int
) -> DebtPayoffRead:
    """GOAL-8 — snowball vs avalanche over every active LOAN with terms, from
    the valuation-corrected balances `get_loan` projects from. Each loan keeps
    its own échéance day: payment n of a loan falls on its n-th next date."""
    today = schedules_service.today()
    accounts = {
        a.id: a for a in accounts_service.list_accounts(session, user, active=True)
        if a.type == AccountType.LOAN
    }
    terms = [d for d in LoanRepository(session).list_all(user.id) if d.account_id in accounts]
    balances = accounts_service.balances(session, user, [accounts[d.account_id] for d in terms])
    debts = [
        Debt(
            key=str(d.account_id),
            outstanding=max(0, -balances[d.account_id]["balance"]),
            annual_rate_percent=d.interest_rate,
            monthly_payment=d.monthly_payment,
        )
        for d in terms
    ]
    first_payment = {str(d.account_id): next_payment_date(d.start_date, today) for d in terms}

    def plan(strategy_: PayoffStrategy, extra_: int):
        try:
            return payoff_plan(debts, strategy=strategy_.value, extra=extra_)
        except LoanNeverAmortisesError as exc:
            raise UnprocessableError(str(exc), details={"field": "extra"}) from exc

    def payoff_date(key: str, payments: int):
        return add_months(first_payment[key], payments - 1)

    def totals(strategy_: PayoffStrategy | None, extra_: int) -> DebtPayoffTotals:
        result = plan(strategy_ or PayoffStrategy.AVALANCHE, extra_)
        return DebtPayoffTotals(
            strategy=strategy_,
            extra=extra_,
            payoff_date=max((payoff_date(o.key, o.payments) for o in result.debts), default=None),
            interest_total=result.interest_total,
        )

    chosen = plan(strategy, extra)
    by_key = {str(d.account_id): d for d in terms}
    debt_by_key = {d.key: d for d in debts}
    return DebtPayoffRead(
        strategy=strategy,
        extra=extra,
        principal_total=chosen.principal_total,
        loans=[
            DebtPayoffLoan(
                account_id=by_key[o.key].account_id,
                name=accounts[by_key[o.key].account_id].name,
                outstanding=debt_by_key[o.key].outstanding,
                interest_rate=by_key[o.key].interest_rate,
                monthly_payment=by_key[o.key].monthly_payment,
                order=o.order,
                payoff_date=payoff_date(o.key, o.payments),
                interest_total=o.interest_total,
            )
            for o in chosen.debts
        ],
        # Without extra both strategies are the same contractual schedules.
        comparison=[
            totals(None, 0),
            totals(PayoffStrategy.SNOWBALL, extra),
            totals(PayoffStrategy.AVALANCHE, extra),
        ],
    )
