"""TXN-4b — guided statement reconciliation.

The arithmetic is deliberately narrow: `reconciled_balance` sums only rows
already RECONCILED (not "everything before the date"), so a transaction that
arrives late — BoursoBank does that — shows up as a candidate at the *next*
close instead of silently corrupting a past one. A close is a proof, not a
draft: nothing is written unless it balances exactly, and it never moves
money — the balance before and after is identical.
"""

from datetime import date
from uuid import UUID

from sqlmodel import Session

from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.models._util import utcnow
from app.models.enums import TransactionStatus
from app.models.reconciliation import Reconciliation
from app.models.transaction import Transaction
from app.models.user import User
from app.repositories.reconciliations import ReconciliationRepository
from app.repositories.transactions import TransactionRepository
from app.schemas.reconciliations import (
    ReconcileCandidate,
    ReconcilePreview,
    ReconciliationCreate,
    ReconciliationRead,
)
from app.services import accounts as accounts_service


class ReconciliationMismatchError(UnprocessableError):
    code = "RECONCILIATION_MISMATCH"


def reconciled_balance(session: Session, user: User, account_id: UUID, as_of: date) -> int:
    """opening + Σ(status = RECONCILED, date ≤ as_of). Rows reconciled before
    v3.1 (no `reconciliation_id`) count too — they were reconciled, they just
    weren't a batch."""
    return accounts_service.balance_of(session, user, account_id, as_of=as_of)[
        "reconciled_balance"
    ]


def preview(
    session: Session, user: User, account_id: UUID, *, statement_date: date, statement_balance: int
) -> ReconcilePreview:
    base = reconciled_balance(session, user, account_id, statement_date)
    latest = ReconciliationRepository(session).latest_for_account(user.id, account_id)
    rows = TransactionRepository(session).list_unreconciled(
        user.id, account_id, date_to=statement_date
    )
    candidates = [
        ReconcileCandidate(
            id=t.id,
            date=t.date,
            amount=t.amount,
            type=t.type,
            status=t.status,
            description=t.description,
            payee_id=t.payee_id,
            suggested=t.status == TransactionStatus.CLEARED,
        )
        for t in rows
    ]
    suggested_total = sum(c.amount for c in candidates if c.suggested)
    return ReconcilePreview(
        statement_date=statement_date,
        statement_balance=statement_balance,
        reconciled_balance=base,
        candidates=candidates,
        suggested_total=suggested_total,
        difference=statement_balance - base - suggested_total,
        latest_statement_date=latest.statement_date if latest else None,
    )


def _validate_ticked(
    session: Session, user: User, account_id: UUID, data: ReconciliationCreate
) -> list[Transaction]:
    ids = list(dict.fromkeys(data.transaction_ids))  # de-duplicated, order kept
    rows = TransactionRepository(session).get_many(user.id, ids)
    if len(rows) != len(ids):
        raise NotFoundError("One or more transactions were not found.")
    for txn in rows:
        if txn.account_id != account_id:
            raise UnprocessableError(
                "Every transaction must belong to the account being reconciled.",
                details={"transaction_id": str(txn.id)},
            )
        if txn.status == TransactionStatus.RECONCILED:
            raise UnprocessableError(
                "A transaction that is already reconciled cannot be ticked again.",
                details={"transaction_id": str(txn.id)},
            )
        if txn.date > data.statement_date:
            raise UnprocessableError(
                "A transaction dated after the statement cannot be part of this close.",
                details={"transaction_id": str(txn.id)},
            )
    return rows


def close(
    session: Session, user: User, account_id: UUID, data: ReconciliationCreate
) -> Reconciliation:
    repo = ReconciliationRepository(session)
    latest = repo.latest_for_account(user.id, account_id)
    if latest is not None and data.statement_date <= latest.statement_date:
        raise UnprocessableError(
            "The statement date must be after the account's latest close "
            f"({latest.statement_date.isoformat()}).",
            details={"latest_statement_date": latest.statement_date.isoformat()},
        )

    base = reconciled_balance(session, user, account_id, data.statement_date)
    rows = _validate_ticked(session, user, account_id, data)
    ticked_total = sum(t.amount for t in rows)
    difference = data.statement_balance - base - ticked_total
    if difference != 0:
        raise ReconciliationMismatchError(
            "The ticked transactions do not balance to the statement.",
            details={"difference": difference},
        )

    reconciliation = Reconciliation(
        user_id=user.id,
        account_id=account_id,
        statement_date=data.statement_date,
        statement_balance=data.statement_balance,
    )
    repo.add(reconciliation)
    session.flush()

    transactions = TransactionRepository(session)
    now = utcnow()
    for txn in rows:
        txn.status = TransactionStatus.RECONCILED
        txn.reconciliation_id = reconciliation.id
        txn.updated_at = now
        transactions.add(txn)

    session.commit()
    session.refresh(reconciliation)
    return reconciliation


def list_for_account(session: Session, user: User, account_id: UUID) -> list[ReconciliationRead]:
    accounts_service.get_account(session, user, account_id)
    repo = ReconciliationRepository(session)
    closes = repo.list_for_account(user.id, account_id)
    counts = repo.transaction_counts([c.id for c in closes])
    return [to_read(c, counts.get(c.id, 0)) for c in closes]


def undo(session: Session, user: User, account_id: UUID, reconciliation_id: UUID) -> None:
    """Latest-only, like import undo is one-shot: reopening an older close
    while a newer one exists would make the newer one's arithmetic wrong."""
    repo = ReconciliationRepository(session)
    reconciliation = repo.get(user.id, reconciliation_id)
    if reconciliation is None or reconciliation.account_id != account_id:
        raise NotFoundError("Reconciliation not found.")
    latest = repo.latest_for_account(user.id, account_id)
    if latest is None or latest.id != reconciliation.id:
        raise ConflictError(
            "Only the account's latest close can be undone.",
            details={"latest_reconciliation_id": str(latest.id) if latest else None},
        )

    transactions = TransactionRepository(session)
    now = utcnow()
    for txn in transactions.list_by_reconciliation(user.id, reconciliation.id):
        txn.status = TransactionStatus.CLEARED
        txn.reconciliation_id = None
        txn.updated_at = now
        transactions.add(txn)
    session.flush()
    repo.delete(reconciliation)
    session.commit()


def to_read(reconciliation: Reconciliation, transaction_count: int) -> ReconciliationRead:
    return ReconciliationRead(
        id=reconciliation.id,
        account_id=reconciliation.account_id,
        statement_date=reconciliation.statement_date,
        statement_balance=reconciliation.statement_balance,
        transaction_count=transaction_count,
        created_at=reconciliation.created_at,
    )
