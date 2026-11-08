from datetime import date
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.core.deps import CurrentUser, DbSession
from app.schemas.reconciliations import (
    ReconcilePreview,
    ReconciliationCreate,
    ReconciliationRead,
)
from app.services import reconciliations as reconciliations_service

router = APIRouter(prefix="/accounts/{account_id}", tags=["reconciliations"])


@router.get("/reconcile", response_model=ReconcilePreview)
def preview_reconciliation(
    account_id: UUID,
    user: CurrentUser,
    session: DbSession,
    statement_date: date = Query(),
    statement_balance: int = Query(description="Centimes; the statement's ending balance."),
) -> ReconcilePreview:
    return reconciliations_service.preview(
        session,
        user,
        account_id,
        statement_date=statement_date,
        statement_balance=statement_balance,
    )


@router.get("/reconciliations", response_model=list[ReconciliationRead])
def list_reconciliations(
    account_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> list[ReconciliationRead]:
    return reconciliations_service.list_for_account(session, user, account_id)


@router.post("/reconciliations", response_model=ReconciliationRead, status_code=201)
def close_reconciliation(
    account_id: UUID,
    body: ReconciliationCreate,
    user: CurrentUser,
    session: DbSession,
) -> ReconciliationRead:
    reconciliation = reconciliations_service.close(session, user, account_id, body)
    return reconciliations_service.to_read(reconciliation, len(set(body.transaction_ids)))


@router.delete("/reconciliations/{reconciliation_id}", status_code=204)
def undo_reconciliation(
    account_id: UUID,
    reconciliation_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> Response:
    reconciliations_service.undo(session, user, account_id, reconciliation_id)
    return Response(status_code=204)
