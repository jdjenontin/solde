from uuid import UUID

from fastapi import APIRouter, Response

from app.core.deps import CurrentUser, DbSession
from app.schemas.loans import LoanDetailsWrite, LoanRead
from app.services import loans as loans_service

router = APIRouter(prefix="/accounts/{account_id}/loan", tags=["loans"])


@router.get("", response_model=LoanRead)
def get_loan(
    account_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> LoanRead:
    return loans_service.get_loan(session, user, account_id)


@router.put("", response_model=LoanRead)
def put_loan(
    account_id: UUID,
    body: LoanDetailsWrite,
    user: CurrentUser,
    session: DbSession,
) -> LoanRead:
    return loans_service.put_loan(session, user, account_id, body)


@router.delete("", status_code=204)
def delete_loan(
    account_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> Response:
    loans_service.delete_loan(session, user, account_id)
    return Response(status_code=204)
