import base64
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date as date_type
from itertools import accumulate
from uuid import UUID

from sqlmodel import Session

from app.core.deps import PaginationParams
from app.core.errors import NotFoundError, UnprocessableError
from app.core.money import format_centimes, sum_centimes
from app.models._util import utcnow
from app.models.enums import CategorySystemKind, CategoryType, TransactionStatus, TransactionType
from app.models.transaction import Transaction, TransactionSplit
from app.models.user import User
from app.repositories.accounts import AccountRepository
from app.repositories.attachments import AttachmentRepository
from app.repositories.categories import CategoryRepository
from app.repositories.payees import PayeeRepository
from app.repositories.tags import TagRepository
from app.repositories.transactions import TransactionRepository
from app.repositories.valuations import ValuationRepository
from app.schemas.transactions import (
    TransactionBulkUpdate,
    TransactionCreate,
    TransactionFilters,
    TransactionRead,
    TransactionSplitIn,
    TransactionUpdate,
)
from app.services import payees as payees_service
from app.services.import_parsing import fingerprint as compute_fingerprint
from app.services.import_parsing import normalise


class SplitSumMismatchError(UnprocessableError):
    code = "SPLIT_SUM_MISMATCH"


@dataclass
class TransactionListResult:
    transactions: list[Transaction]
    next_cursor: str | None


def _encode_cursor(txn: Transaction) -> str:
    raw = f"{txn.date.isoformat()}|{txn.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode_cursor(cursor: str) -> tuple[date_type, UUID]:
    raw = base64.urlsafe_b64decode(cursor.encode()).decode()
    date_str, id_str = raw.split("|", 1)
    return date_type.fromisoformat(date_str), UUID(id_str)


def fingerprint_for(account_id: UUID, date: date_type, amount: int, description: str | None) -> str:
    """Every INCOME/EXPENSE transaction gets a fingerprint — manual entries
    too, not just imported ones — so a later bank import can recognise a
    hand-entered row as its own match candidate (`docs/import.md`
    §5/§6.4) instead of only ever comparing against previously-imported
    rows."""
    normalised_desc, _ = normalise(description or "")
    return compute_fingerprint(account_id, date.isoformat(), amount, normalised_desc)


def validate_amount_sign(txn_type: TransactionType, amount: int) -> None:
    if amount == 0:
        raise UnprocessableError("Transaction amount cannot be zero.")
    if txn_type == TransactionType.INCOME and amount < 0:
        raise UnprocessableError("Income transactions must have a positive amount.")
    if txn_type == TransactionType.EXPENSE and amount > 0:
        raise UnprocessableError("Expense transactions must have a negative amount.")


def _validate_splits(amount: int, splits: list[TransactionSplitIn]) -> None:
    if not splits:
        raise UnprocessableError("A split transaction needs at least one split line.")
    total = sum_centimes([s.amount for s in splits])
    if total != amount:
        raise SplitSumMismatchError(
            f"Splits ({format_centimes(total)}) must equal the transaction amount "
            f"({format_centimes(amount)}).",
            details={"splits_total": total, "amount": amount},
        )


def validate_category_type(
    session: Session, user: User, category_id: UUID, txn_type: TransactionType
) -> None:
    category = CategoryRepository(session).require(user.id, category_id)
    if category.system_kind == CategorySystemKind.ADJUSTMENT.value:
        # ACC-6: the one category that carries both signs — an adjustment is
        # INCOME or EXPENSE depending on which way the balance was off.
        return
    expected = CategoryType.INCOME if txn_type == TransactionType.INCOME else CategoryType.EXPENSE
    if category.type != expected:
        raise UnprocessableError(
            f"A {expected.value.lower()} category is required for a {txn_type.value.lower()} "
            "transaction."
        )


def _validate_tags(session: Session, user: User, tag_ids: list[UUID]) -> list[UUID]:
    repo = TagRepository(session)
    for tag_id in tag_ids:
        if repo.get(user.id, tag_id) is None:
            raise NotFoundError(f"Tag {tag_id} not found.")
    return tag_ids


def get_transaction(session: Session, user: User, transaction_id: UUID) -> Transaction:
    return TransactionRepository(session).require(user.id, transaction_id)


def to_reads(session: Session, transactions: list[Transaction]) -> list[TransactionRead]:
    """`TransactionRead`s with their splits and tags — two queries however
    many rows."""
    repo = TransactionRepository(session)
    ids = [t.id for t in transactions]
    splits, tag_ids = repo.splits_for(ids), repo.tag_ids_for(ids)
    attachments = AttachmentRepository(session).counts(ids)
    return [
        TransactionRead.model_validate(
            {
                **txn.model_dump(),
                "splits": [s.model_dump() for s in splits.get(txn.id, [])],
                "tag_ids": tag_ids.get(txn.id, []),
                "attachment_count": attachments.get(txn.id, 0),
            }
        )
        for txn in transactions
    ]


def list_transactions(
    session: Session,
    user: User,
    *,
    pagination: PaginationParams,
    filters: TransactionFilters,
) -> TransactionListResult:
    after = _decode_cursor(pagination.cursor) if pagination.cursor else None
    repo = TransactionRepository(session)
    criteria = filters.model_dump()
    criteria["type_"] = criteria.pop("type")
    rows = repo.list(
        user.id,
        **criteria,
        after=after,
        limit=pagination.limit + 1,
    )

    next_cursor = None
    if len(rows) > pagination.limit:
        next_cursor = _encode_cursor(rows[pagination.limit - 1])
        rows = rows[: pagination.limit]

    return TransactionListResult(transactions=rows, next_cursor=next_cursor)


def _apply_rules_on_entry(
    session: Session,
    user: User,
    *,
    data: TransactionCreate,
    category_id: UUID | None,
    payee_id: UUID | None,
    tag_ids: list[UUID],
) -> tuple[UUID | None, UUID | None, list[UUID]]:
    """Fill in what the user left blank from the first matching rule.

    Imported here rather than at module scope: `services.rules` reaches back
    into this module's validation helpers, and the cycle only resolves at call
    time.
    """
    from app.services import rules as rules_service

    payee_name = data.payee_name
    if payee_name is None and payee_id is not None:
        payee = PayeeRepository(session).get(user.id, payee_id)
        payee_name = payee.name if payee else None

    suggestion = rules_service.suggest_for(
        session,
        user,
        amount=data.amount,
        description=data.description,
        payee_name=payee_name,
        txn_type=data.type,
    )
    if suggestion.rule_id is None:
        return category_id, payee_id, tag_ids

    if category_id is None:
        category_id = suggestion.category_id
    if payee_id is None:
        payee_id = suggestion.payee_id
    if suggestion.tag_ids:
        merged = list(dict.fromkeys([*tag_ids, *suggestion.tag_ids]))
        tag_ids = _validate_tags(session, user, merged)
    return category_id, payee_id, tag_ids


def create_transaction(session: Session, user: User, data: TransactionCreate) -> Transaction:
    if data.type == TransactionType.TRANSFER:
        raise UnprocessableError("Use POST /transfers to create a transfer.")
    AccountRepository(session).require(user.id, data.account_id)
    validate_amount_sign(data.type, data.amount)

    category_id = data.category_id
    is_split = bool(data.splits)
    payee_id = payees_service.resolve_payee(
        session, user, payee_id=data.payee_id, payee_name=data.payee_name
    )
    tag_ids = _validate_tags(session, user, data.tag_ids)

    if is_split:
        _validate_splits(data.amount, data.splits)
        for split in data.splits:
            validate_category_type(session, user, split.category_id, data.type)
        category_id = None
    else:
        # RULE-2: rules run on manual entry too, but only ever *fill blanks* —
        # a rule must never overwrite something the user typed. A split
        # transaction is a deliberate hand-construction, so rules skip it
        # entirely (same as the retroactive run).
        category_id, payee_id, tag_ids = _apply_rules_on_entry(
            session,
            user,
            data=data,
            category_id=category_id,
            payee_id=payee_id,
            tag_ids=tag_ids,
        )
        if data.type == TransactionType.EXPENSE and category_id is None:
            raise UnprocessableError("category_id is required for an expense without splits.")
        if category_id is not None:
            validate_category_type(session, user, category_id, data.type)

    txn = Transaction(
        user_id=user.id,
        account_id=data.account_id,
        date=data.date,
        amount=data.amount,
        type=data.type,
        status=data.status,
        category_id=category_id,
        is_split=is_split,
        payee_id=payee_id,
        description=data.description,
        note=data.note,
        fingerprint=fingerprint_for(data.account_id, data.date, data.amount, data.description),
    )
    repo = TransactionRepository(session)
    repo.add(txn)
    session.flush()

    if is_split:
        repo.replace_splits(
            txn.id,
            [
                TransactionSplit(
                    transaction_id=txn.id, category_id=s.category_id, amount=s.amount, note=s.note
                )
                for s in data.splits
            ],
        )
    if tag_ids:
        repo.replace_tags(txn.id, tag_ids)

    session.commit()
    session.refresh(txn)
    return txn


def update_transaction(
    session: Session, user: User, transaction_id: UUID, data: TransactionUpdate
) -> Transaction:
    txn = TransactionRepository(session).require(user.id, transaction_id)
    edits = data.model_fields_set - {"status"}
    # Edits are checked against the row as it stands, before any status change
    # in the same body could unlock it.
    if edits:
        _apply_edits(session, user, txn, data, edits)
    if data.status is not None:
        _set_status(txn, data.status)
    txn.updated_at = utcnow()
    session.commit()
    session.refresh(txn)
    return txn


def _apply_edits(
    session: Session, user: User, txn: Transaction, data: TransactionUpdate, fields_set: set[str]
) -> None:
    repo = TransactionRepository(session)
    if txn.type == TransactionType.TRANSFER:
        raise UnprocessableError("Transfers are edited as a pair via /transfers.")
    if txn.status == TransactionStatus.RECONCILED:
        raise UnprocessableError("Reconciled transactions cannot be edited.")

    if "account_id" in fields_set:
        AccountRepository(session).require(user.id, data.account_id)
        txn.account_id = data.account_id

    new_amount = data.amount if "amount" in fields_set else txn.amount
    if "amount" in fields_set:
        validate_amount_sign(txn.type, new_amount)

    if "splits" in fields_set:
        new_splits = data.splits or []
        is_split = len(new_splits) > 0
        if is_split:
            _validate_splits(new_amount, new_splits)
            for split in new_splits:
                validate_category_type(session, user, split.category_id, txn.type)
            txn.category_id = None
        else:
            resolved_category_id = (
                data.category_id if "category_id" in fields_set else txn.category_id
            )
            if txn.type == TransactionType.EXPENSE and resolved_category_id is None:
                raise UnprocessableError("category_id is required for an expense without splits.")
            if resolved_category_id is not None:
                validate_category_type(session, user, resolved_category_id, txn.type)
            txn.category_id = resolved_category_id
        txn.is_split = is_split
        repo.replace_splits(
            txn.id,
            [
                TransactionSplit(
                    transaction_id=txn.id, category_id=s.category_id, amount=s.amount, note=s.note
                )
                for s in new_splits
            ],
        )
    else:
        if txn.is_split and "amount" in fields_set:
            raise UnprocessableError(
                "Provide `splits` together with `amount` when editing a split transaction."
            )
        if "category_id" in fields_set:
            if txn.is_split:
                raise UnprocessableError("Clear `splits` before setting a single `category_id`.")
            if txn.type == TransactionType.EXPENSE and data.category_id is None:
                raise UnprocessableError("category_id is required for an expense without splits.")
            if data.category_id is not None:
                validate_category_type(session, user, data.category_id, txn.type)
            txn.category_id = data.category_id

    if "amount" in fields_set:
        txn.amount = new_amount
    if "date" in fields_set:
        txn.date = data.date
    if "description" in fields_set:
        txn.description = data.description
    if "note" in fields_set:
        txn.note = data.note
    if "payee_id" in fields_set or "payee_name" in fields_set:
        txn.payee_id = payees_service.resolve_payee(
            session, user, payee_id=data.payee_id, payee_name=data.payee_name
        )
    if "tag_ids" in fields_set:
        tag_ids = _validate_tags(session, user, data.tag_ids or [])
        repo.replace_tags(txn.id, tag_ids)

    if fields_set & {"account_id", "date", "amount", "description"}:
        txn.fingerprint = fingerprint_for(txn.account_id, txn.date, txn.amount, txn.description)


def delete_transaction(session: Session, user: User, transaction_id: UUID) -> None:
    repo = TransactionRepository(session)
    txn = repo.require(user.id, transaction_id)
    if txn.type == TransactionType.TRANSFER:
        raise UnprocessableError("Transfers are deleted as a pair via /transfers.")
    if txn.status == TransactionStatus.RECONCILED:
        raise UnprocessableError("Reconciled transactions cannot be deleted.")
    repo.delete(txn)
    session.flush()  # cascades its attachment rows
    AttachmentRepository(session).delete_orphan_blobs()
    session.commit()


def _set_status(txn: Transaction, status: TransactionStatus) -> None:
    """TXN-4b: a row a statement close locked stays RECONCILED until that
    close is undone — otherwise the close's proof would silently stop
    holding. Rows reconciled by hand (no `reconciliation_id`) are free."""
    if txn.reconciliation_id is not None and status != TransactionStatus.RECONCILED:
        raise UnprocessableError(
            "This transaction belongs to a statement close; undo the close first.",
            details={"reconciliation_id": str(txn.reconciliation_id)},
        )
    txn.status = status
    txn.updated_at = utcnow()


def _get_all(session: Session, user: User, ids: list[UUID]) -> list[Transaction]:
    by_id = {t.id: t for t in TransactionRepository(session).get_many(user.id, ids)}
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise NotFoundError(f"Transaction {missing[0]} not found.")
    return [by_id[i] for i in dict.fromkeys(ids)]


def bulk_update(session: Session, user: User, data: TransactionBulkUpdate) -> list[Transaction]:
    """All or nothing: one unknown id, or one row its own PATCH would refuse,
    refuses the batch — nothing is committed before every row has passed."""
    transactions = _get_all(session, user, data.ids)
    tags_by_txn = TransactionRepository(session).tag_ids_for([t.id for t in transactions])
    for txn in transactions:
        edit: dict = {}
        if data.category_id is not None:
            edit["category_id"] = data.category_id
        if data.add_tag_ids or data.remove_tag_ids:
            kept = [t for t in tags_by_txn.get(txn.id, []) if t not in data.remove_tag_ids]
            edit["tag_ids"] = list(dict.fromkeys([*kept, *data.add_tag_ids]))
        if edit:
            _apply_edits(session, user, txn, TransactionUpdate(**edit), set(edit))
        if data.status is not None:
            _set_status(txn, data.status)
        txn.updated_at = utcnow()
    session.commit()
    for txn in transactions:
        session.refresh(txn)
    return transactions


def bulk_delete(session: Session, user: User, ids: list[UUID]) -> None:
    """All or nothing, with `DELETE /transactions/{id}`'s refusals: transfer
    legs (deleted as a pair via /transfers) and reconciled rows."""
    repo = TransactionRepository(session)
    transactions = _get_all(session, user, ids)
    for txn in transactions:
        if txn.type == TransactionType.TRANSFER:
            raise UnprocessableError(
                "Transfers are deleted as a pair via /transfers.", details={"id": str(txn.id)}
            )
        if txn.status == TransactionStatus.RECONCILED:
            raise UnprocessableError(
                "Reconciled transactions cannot be deleted.", details={"id": str(txn.id)}
            )
    for txn in transactions:
        repo.delete(txn)
    session.flush()  # cascades their attachment rows
    AttachmentRepository(session).delete_orphan_blobs()
    session.commit()


def running_balances(
    session: Session, user: User, account_id: UUID, transactions: list[Transaction]
) -> dict[UUID, int]:
    """The account's balance just after each of `transactions`, in register
    order `(date, id)`, under the balance rule: from the opening balance, or
    from the latest valuation dated ≤ the row — a row on the valuation's own
    day shows the valuation, that day's closing fact. One ledger read."""
    account = AccountRepository(session).require(user.id, account_id)
    points = TransactionRepository(session).ledger_points(user.id, account_id)
    valuations = ValuationRepository(session).list_for_accounts(user.id, [account_id])
    valuations_asc = valuations.get(account_id, [])

    dates = [day for day, _, _ in points]
    prefix = list(accumulate(amount for _, _, amount in points))
    position = {txn_id: i for i, (_, txn_id, _) in enumerate(points)}

    def ledger_through(day: date_type) -> int:
        index = bisect_right(dates, day)
        return prefix[index - 1] if index else 0

    result: dict[UUID, int] = {}
    for txn in transactions:
        if txn.id not in position:
            continue
        ledger = prefix[position[txn.id]]
        valuation = next((v for v in reversed(valuations_asc) if v.date <= txn.date), None)
        if valuation is None:
            result[txn.id] = account.opening_balance + ledger
        elif valuation.date == txn.date:
            result[txn.id] = valuation.value
        else:
            result[txn.id] = valuation.value + ledger - ledger_through(valuation.date)
    return result
