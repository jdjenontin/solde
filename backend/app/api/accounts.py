from datetime import date
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.core.deps import CurrentUser, DbSession
from app.models.enums import AccountType
from app.schemas.accounts import (
    AccountCreate,
    AccountFlows,
    AccountRead,
    AccountUpdate,
    AdjustmentCreate,
)
from app.schemas.transactions import TransactionRead
from app.schemas.valuations import ValuationCreate, ValuationRead
from app.services import accounts as accounts_service
from app.services import schedules as schedules_service
from app.services import transactions as transactions_service

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.get("", response_model=list[AccountRead])
def list_accounts(
    user: CurrentUser,
    session: DbSession,
    active: bool | None = Query(default=None),
    on_budget: bool | None = Query(default=None),
    type_: AccountType | None = Query(default=None, alias="type"),
) -> list[AccountRead]:
    accounts = accounts_service.list_accounts(
        session, user, active=active, on_budget=on_budget, account_type=type_
    )
    return accounts_service.to_reads(session, user, accounts)


@router.post("", response_model=AccountRead, status_code=201)
def create_account(body: AccountCreate, user: CurrentUser, session: DbSession) -> AccountRead:
    account = accounts_service.create_account(session, user, body)
    return accounts_service.to_reads(session, user, [account])[0]


@router.get("/{account_id}", response_model=AccountRead)
def get_account(account_id: UUID, user: CurrentUser, session: DbSession) -> AccountRead:
    account = accounts_service.get_account(session, user, account_id)
    return accounts_service.to_reads(session, user, [account])[0]


@router.patch("/{account_id}", response_model=AccountRead)
def update_account(
    account_id: UUID, body: AccountUpdate, user: CurrentUser, session: DbSession
) -> AccountRead:
    account = accounts_service.update_account(session, user, account_id, body)
    return accounts_service.to_reads(session, user, [account])[0]


@router.get("/{account_id}/flows", response_model=AccountFlows)
def account_flows(
    account_id: UUID,
    user: CurrentUser,
    session: DbSession,
    date_from: date | None = Query(default=None, alias="from", description="default: 1 January"),
    date_to: date | None = Query(default=None, alias="to", description="default: today"),
) -> AccountFlows:
    """Income, spending and transfers over a period, and the gain they leave
    unexplained — an investment's contributions vs its performance."""
    today = schedules_service.today()
    return accounts_service.flows(
        session,
        user,
        account_id,
        date_from=date_from or today.replace(month=1, day=1),
        date_to=date_to or today,
    )


@router.post("/{account_id}/adjustments", response_model=TransactionRead, status_code=201)
def create_adjustment(
    account_id: UUID, body: AdjustmentCreate, user: CurrentUser, session: DbSession
) -> TransactionRead:
    txn = accounts_service.create_adjustment(session, user, account_id, body)
    return transactions_service.to_reads(session, [txn])[0]


# ── ACC-7: valuations ───────────────────────────────────────────────────


@router.get("/{account_id}/valuations", response_model=list[ValuationRead])
def list_valuations(account_id: UUID, user: CurrentUser, session: DbSession) -> list[ValuationRead]:
    rows = accounts_service.list_valuations(session, user, account_id)
    return [ValuationRead.model_validate(v, from_attributes=True) for v in rows]


@router.post("/{account_id}/valuations", response_model=ValuationRead, status_code=201)
def record_valuation(
    account_id: UUID, body: ValuationCreate, user: CurrentUser, session: DbSession
) -> ValuationRead:
    valuation = accounts_service.record_valuation(session, user, account_id, body)
    return ValuationRead.model_validate(valuation, from_attributes=True)


@router.delete("/{account_id}/valuations/{valuation_id}", status_code=204)
def delete_valuation(
    account_id: UUID, valuation_id: UUID, user: CurrentUser, session: DbSession
) -> Response:
    accounts_service.delete_valuation(session, user, account_id, valuation_id)
    return Response(status_code=204)
