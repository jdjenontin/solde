from uuid import UUID

from fastapi import APIRouter

from app.core.deps import CurrentUser, DbSession
from app.models.enums import TransactionStatus
from app.models.transaction import Transaction
from app.schemas.transfers import TransferCreate, TransferRead, TransferUpdate
from app.services import transfers as transfers_service

router = APIRouter(prefix="/transfers", tags=["transfers"])


def _to_read(from_leg: Transaction, to_leg: Transaction) -> TransferRead:
    return TransferRead(
        transfer_group_id=from_leg.transfer_group_id,
        from_account_id=from_leg.account_id,
        to_account_id=to_leg.account_id,
        amount=to_leg.amount,
        date=from_leg.date,
        note=from_leg.note,
        from_transaction_id=from_leg.id,
        to_transaction_id=to_leg.id,
        locked=TransactionStatus.RECONCILED in (from_leg.status, to_leg.status),
    )


@router.post("", response_model=TransferRead, status_code=201)
def create_transfer(
    body: TransferCreate,
    user: CurrentUser,
    session: DbSession,
) -> TransferRead:
    from_leg, to_leg = transfers_service.create_transfer(session, user, body)
    return _to_read(from_leg, to_leg)


@router.get("/{transfer_group_id}", response_model=TransferRead)
def get_transfer(
    transfer_group_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> TransferRead:
    from_leg, to_leg = transfers_service.get_transfer(session, user, transfer_group_id)
    return _to_read(from_leg, to_leg)


@router.patch("/{transfer_group_id}", response_model=TransferRead)
def update_transfer(
    transfer_group_id: UUID,
    body: TransferUpdate,
    user: CurrentUser,
    session: DbSession,
) -> TransferRead:
    """Both legs at once; refused while either leg is reconciled."""
    from_leg, to_leg = transfers_service.update_transfer(session, user, transfer_group_id, body)
    return _to_read(from_leg, to_leg)


@router.delete("/{transfer_group_id}", status_code=204)
def delete_transfer(
    transfer_group_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> None:
    transfers_service.delete_transfer(session, user, transfer_group_id)
