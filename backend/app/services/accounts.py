from datetime import date, timedelta
from uuid import UUID

from sqlmodel import Session

from app.core.clock import today
from app.core.errors import NotFoundError, UnprocessableError
from app.models._util import utcnow
from app.models.account import Account
from app.models.enums import AccountType, TransactionType
from app.models.transaction import Transaction
from app.models.user import User
from app.models.valuation import AccountValuation
from app.repositories.accounts import AccountRepository
from app.repositories.reconciliations import ReconciliationRepository
from app.repositories.transactions import TransactionRepository
from app.repositories.valuations import ValuationRepository
from app.schemas.accounts import (
    AccountCreate,
    AccountFlows,
    AccountRead,
    AccountUpdate,
    AdjustmentCreate,
)
from app.schemas.transactions import TransactionCreate
from app.schemas.valuations import ValuationCreate
from app.services import transactions as transactions_service
from app.services.categories import ADJUSTMENT_CATEGORY_NAME, get_or_create_adjustment_category

_ZERO_BALANCES = {"balance": 0, "cleared_balance": 0, "reconciled_balance": 0}


def create_account(session: Session, user: User, data: AccountCreate) -> Account:
    account = AccountRepository(session).add(Account(user_id=user.id, **data.model_dump()))
    session.commit()
    session.refresh(account)
    return account


def get_account(session: Session, user: User, account_id: UUID) -> Account:
    return AccountRepository(session).require(user.id, account_id)


def list_accounts(
    session: Session,
    user: User,
    *,
    active: bool | None = None,
    on_budget: bool | None = None,
    account_type: AccountType | None = None,
) -> list[Account]:
    return AccountRepository(session).list(
        user.id, active=active, on_budget=on_budget, account_type=account_type
    )


def update_account(session: Session, user: User, account_id: UUID, data: AccountUpdate) -> Account:
    """PATCH semantics; archiving is `is_active: false`."""
    account = get_account(session, user, account_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(account, field, value)
    account.updated_at = utcnow()
    session.commit()
    session.refresh(account)
    return account


def balances(
    session: Session, user: User, accounts: list[Account], *, as_of: date | None = None
) -> dict[UUID, dict[str, int]]:
    """The balance rule (ACC-7) — the one place a balance is derived. For an
    account with a valuation V (the latest dated ≤ `as_of`, never after today):

        balance(t) = V.value + Σ amount where V.date < date ≤ t

    otherwise `opening_balance + Σ amount where date ≤ t`. Same for the
    cleared/reconciled figures, summing only those rows after V.date.
    Valuations are refused on on_budget accounts, so every balance the
    conservation identity sums is still `opening + Σ`. Two queries however
    many accounts are rendered."""
    if not accounts:
        return {}
    latest = ValuationRepository(session).latest_before(
        user.id, [a.id for a in accounts], as_of=as_of
    )
    sums = AccountRepository(session).transaction_sums(
        user.id, {a.id: latest[a.id].date if a.id in latest else None for a in accounts}, as_of=as_of
    )
    result: dict[UUID, dict[str, int]] = {}
    for account in accounts:
        base = latest[account.id].value if account.id in latest else account.opening_balance
        derived = sums.get(account.id, _ZERO_BALANCES)
        result[account.id] = {key: base + derived[key] for key in _ZERO_BALANCES}
    return result


def balance_of(
    session: Session, user: User, account_id: UUID, *, as_of: date | None = None
) -> dict[str, int]:
    account = get_account(session, user, account_id)
    return balances(session, user, [account], as_of=as_of)[account.id]


def to_reads(session: Session, user: User, accounts: list[Account]) -> list[AccountRead]:
    """`AccountRead`s with derived balances and the latest valuation date —
    three queries however many accounts."""
    ids = [a.id for a in accounts]
    latest = ValuationRepository(session).latest_before(user.id, ids)
    imported = TransactionRepository(session).last_import_per_account(user.id, ids)
    reconciled = ReconciliationRepository(session).latest_dates(user.id, ids)
    figures = balances(session, user, accounts)
    return [
        AccountRead.model_validate(
            {
                **account.model_dump(),
                **figures[account.id],
                "latest_valuation_date": latest[account.id].date if account.id in latest else None,
                "last_imported_at": imported.get(account.id),
                "last_reconciled_on": reconciled.get(account.id),
            }
        )
        for account in accounts
    ]


def flows(
    session: Session, user: User, account_id: UUID, *, date_from: date, date_to: date
) -> AccountFlows:
    if date_from > date_to:
        raise UnprocessableError("`from` must not be after `to`.")
    account = get_account(session, user, account_id)
    start = balances(session, user, [account], as_of=date_from - timedelta(days=1))[account.id]
    end = balances(session, user, [account], as_of=date_to)[account.id]
    by_kind = TransactionRepository(session).flows(
        user.id, account_id, date_from=date_from, date_to=date_to
    )
    income, expense = by_kind.get("INCOME", 0), by_kind.get("EXPENSE", 0)
    transfers_in, transfers_out = by_kind.get("TRANSFER_IN", 0), by_kind.get("TRANSFER_OUT", 0)
    change = end["balance"] - start["balance"]
    return AccountFlows(
        account_id=account_id,
        date_from=date_from,
        date_to=date_to,
        balance_start=start["balance"],
        balance_end=end["balance"],
        income=income,
        expense=expense,
        transfers_in=transfers_in,
        transfers_out=transfers_out,
        net_contributions=transfers_in + transfers_out,
        gain=change - (income + expense + transfers_in + transfers_out),
    )


# ── ACC-7: valuations ───────────────────────────────────────────────────


def list_valuations(session: Session, user: User, account_id: UUID) -> list[AccountValuation]:
    get_account(session, user, account_id)
    return ValuationRepository(session).list_for_account(user.id, account_id)


def record_valuation(
    session: Session, user: User, account_id: UUID, data: ValuationCreate
) -> AccountValuation:
    """"The ledger can't see it" → a valuation. Off-budget only, by
    construction: an on-budget balance feeds the conservation identity, and a
    valuation moving it would make Ready-to-Assign absorb a phantom. Sign
    follows the account rather than being guessed."""
    account = get_account(session, user, account_id)
    if account.on_budget:
        raise UnprocessableError(
            "Valuations are for off-budget accounts; on a budget account, record an adjustment.",
            details={"field": "account_id"},
        )
    if data.date > today():
        raise UnprocessableError(
            "A valuation cannot be dated in the future.", details={"field": "date"}
        )
    if account.is_liability and data.value > 0:
        raise UnprocessableError(
            "A liability's valuation is its outstanding capital, entered as a negative amount.",
            details={"field": "value"},
        )
    if not account.is_liability and data.value < 0:
        raise UnprocessableError(
            "An asset's valuation cannot be negative.", details={"field": "value"}
        )

    repo = ValuationRepository(session)
    valuation = repo.get_by_date(user.id, account_id, data.date)
    if valuation is None:
        valuation = AccountValuation(
            user_id=user.id, account_id=account_id, date=data.date, value=data.value, note=data.note
        )
    else:
        valuation.value = data.value
        valuation.note = data.note
    repo.add(valuation)
    session.commit()
    session.refresh(valuation)
    return valuation


def delete_valuation(session: Session, user: User, account_id: UUID, valuation_id: UUID) -> None:
    """Balances fall back to the previous valuation, or to the ledger."""
    repo = ValuationRepository(session)
    valuation = repo.require(user.id, valuation_id)
    if valuation.account_id != account_id:
        raise NotFoundError("Valuation not found.")
    repo.delete(valuation)
    session.commit()


def create_adjustment(
    session: Session, user: User, account_id: UUID, data: AdjustmentCreate
) -> Transaction:
    """ACC-6 — "the ledger should have seen it": a signed correction on the
    system ADJUSTMENT category. It is an ordinary transaction in every other
    respect (fingerprinted, exportable, CLEARED), and since the category is
    excluded from the budget the amount flows through Ready-to-Assign — the
    conservation identity holds because the account balance moved by exactly
    the amount RTA absorbed. Nothing is written until the one commit inside
    `create_transaction`, which also covers the lazily created category."""
    get_account(session, user, account_id)
    category = get_or_create_adjustment_category(session, user)
    return transactions_service.create_transaction(
        session,
        user,
        TransactionCreate(
            account_id=account_id,
            date=data.date,
            amount=data.amount,
            type=TransactionType.INCOME if data.amount > 0 else TransactionType.EXPENSE,
            category_id=category.id,
            description=ADJUSTMENT_CATEGORY_NAME,
            note=data.note,
        ),
    )
