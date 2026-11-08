from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.core.deps import CurrentUser, DbSession, Pagination
from app.schemas.common import Page
from app.schemas.transactions import (
    TransactionBulkDelete,
    TransactionBulkUpdate,
    TransactionCreate,
    TransactionFilters,
    TransactionRead,
    TransactionUpdate,
)
from app.services import transactions as transactions_service

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.get("", response_model=Page[TransactionRead])
def list_transactions(
    user: CurrentUser,
    session: DbSession,
    pagination: Pagination,
    filters: Annotated[TransactionFilters, Query()],
) -> Page[TransactionRead]:
    result = transactions_service.list_transactions(
        session, user, pagination=pagination, filters=filters
    )
    reads = transactions_service.to_reads(session, result.transactions)
    if filters.account_id is not None:
        running = transactions_service.running_balances(
            session, user, filters.account_id, result.transactions
        )
        for read in reads:
            read.running_balance = running.get(read.id)
    return Page(data=reads, next_cursor=result.next_cursor)


@router.post("", response_model=TransactionRead, status_code=201)
def create_transaction(
    body: TransactionCreate, user: CurrentUser, session: DbSession
) -> TransactionRead:
    txn = transactions_service.create_transaction(session, user, body)
    return transactions_service.to_reads(session, [txn])[0]


@router.patch("", response_model=list[TransactionRead])
def bulk_update(
    body: TransactionBulkUpdate, user: CurrentUser, session: DbSession
) -> list[TransactionRead]:
    updated = transactions_service.bulk_update(session, user, body)
    return transactions_service.to_reads(session, updated)


@router.post("/bulk-delete", status_code=204)
def bulk_delete(body: TransactionBulkDelete, user: CurrentUser, session: DbSession) -> None:
    """All or nothing; refuses transfer legs and reconciled rows."""
    transactions_service.bulk_delete(session, user, body.ids)


@router.get("/{transaction_id}", response_model=TransactionRead)
def get_transaction(transaction_id: UUID, user: CurrentUser, session: DbSession) -> TransactionRead:
    txn = transactions_service.get_transaction(session, user, transaction_id)
    return transactions_service.to_reads(session, [txn])[0]


@router.patch("/{transaction_id}", response_model=TransactionRead)
def update_transaction(
    transaction_id: UUID, body: TransactionUpdate, user: CurrentUser, session: DbSession
) -> TransactionRead:
    txn = transactions_service.update_transaction(session, user, transaction_id, body)
    return transactions_service.to_reads(session, [txn])[0]


@router.delete("/{transaction_id}", status_code=204)
def delete_transaction(transaction_id: UUID, user: CurrentUser, session: DbSession) -> None:
    transactions_service.delete_transaction(session, user, transaction_id)
