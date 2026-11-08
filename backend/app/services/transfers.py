from uuid import UUID, uuid4

from sqlmodel import Session

from app.core.errors import NotFoundError, UnprocessableError
from app.models._util import utcnow
from app.models.enums import TransactionStatus, TransactionType
from app.models.transaction import Transaction
from app.models.user import User
from app.repositories.accounts import AccountRepository
from app.repositories.attachments import AttachmentRepository
from app.repositories.transactions import TransactionRepository
from app.schemas.transfers import TransferCreate, TransferUpdate


def create_transfer(
    session: Session, user: User, data: TransferCreate
) -> tuple[Transaction, Transaction]:
    if data.from_account_id == data.to_account_id:
        raise UnprocessableError("A transfer needs two different accounts.")

    account_repo = AccountRepository(session)
    if account_repo.get(user.id, data.from_account_id) is None:
        raise NotFoundError("Source account not found.")
    if account_repo.get(user.id, data.to_account_id) is None:
        raise NotFoundError("Destination account not found.")

    group_id = uuid4()
    repo = TransactionRepository(session)
    from_leg = Transaction(
        user_id=user.id,
        account_id=data.from_account_id,
        date=data.date,
        amount=-data.amount,
        type=TransactionType.TRANSFER,
        transfer_group_id=group_id,
        note=data.note,
    )
    to_leg = Transaction(
        user_id=user.id,
        account_id=data.to_account_id,
        date=data.date,
        amount=data.amount,
        type=TransactionType.TRANSFER,
        transfer_group_id=group_id,
        note=data.note,
    )
    repo.add(from_leg)
    repo.add(to_leg)
    session.commit()
    session.refresh(from_leg)
    session.refresh(to_leg)
    return from_leg, to_leg


def get_transfer(
    session: Session, user: User, transfer_group_id: UUID
) -> tuple[Transaction, Transaction]:
    legs = TransactionRepository(session).get_transfer_legs(user.id, transfer_group_id)
    if len(legs) != 2:
        raise NotFoundError("Transfer not found.")
    from_leg = next(leg for leg in legs if leg.amount < 0)
    to_leg = next(leg for leg in legs if leg.amount > 0)
    return from_leg, to_leg


def update_transfer(
    session: Session, user: User, transfer_group_id: UUID, data: TransferUpdate
) -> tuple[Transaction, Transaction]:
    """Edits both legs in one commit, so they can never drift apart: the
    pair keeps its group, statuses, tags and attachments."""
    from_leg, to_leg = get_transfer(session, user, transfer_group_id)
    if TransactionStatus.RECONCILED in (from_leg.status, to_leg.status):
        raise UnprocessableError("A transfer with a reconciled leg cannot be edited.")

    from_account_id = data.from_account_id or from_leg.account_id
    to_account_id = data.to_account_id or to_leg.account_id
    if from_account_id == to_account_id:
        raise UnprocessableError("A transfer needs two different accounts.")

    account_repo = AccountRepository(session)
    if (
        from_account_id != from_leg.account_id
        and account_repo.get(user.id, from_account_id) is None
    ):
        raise NotFoundError("Source account not found.")
    if to_account_id != to_leg.account_id and account_repo.get(user.id, to_account_id) is None:
        raise NotFoundError("Destination account not found.")
    from_leg.account_id = from_account_id
    to_leg.account_id = to_account_id

    if data.amount is not None:
        from_leg.amount = -data.amount
        to_leg.amount = data.amount
    if data.date is not None:
        from_leg.date = to_leg.date = data.date
    if "note" in data.model_fields_set:
        from_leg.note = to_leg.note = data.note

    from_leg.updated_at = to_leg.updated_at = utcnow()
    session.commit()
    session.refresh(from_leg)
    session.refresh(to_leg)
    return from_leg, to_leg


def delete_transfer(session: Session, user: User, transfer_group_id: UUID) -> None:
    repo = TransactionRepository(session)
    legs = repo.get_transfer_legs(user.id, transfer_group_id)
    if len(legs) != 2:
        raise NotFoundError("Transfer not found.")
    if any(leg.status == TransactionStatus.RECONCILED for leg in legs):
        raise UnprocessableError("A transfer with a reconciled leg cannot be deleted.")
    for leg in legs:
        repo.delete(leg)
    session.flush()  # cascades the legs' attachment rows
    AttachmentRepository(session).delete_orphan_blobs()
    session.commit()
