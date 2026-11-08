"""Orchestrates the import pipeline end-to-end (`docs/import.md`):
upload -> parse -> classify -> preview (draft, nothing written) -> commit
(insert NEW/confirmed rows) -> undo (delete by `import_batch_id`).

The draft preview is transient, TTL'd state in `import_drafts` — never ledger
data: nothing reaches `transactions` until the commit, which deletes the draft
in the same unit of work. It lives in Postgres rather than process memory so
that the preview and the commit may be served by different instances.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from pydantic import TypeAdapter
from sqlmodel import Session

from app.core.errors import NotFoundError, UnprocessableError
from app.models._util import utcnow
from app.models.enums import TransactionStatus, TransactionType
from app.models.import_draft import ImportDraft
from app.models.transaction import Transaction
from app.models.user import User
from app.repositories.accounts import AccountRepository
from app.repositories.attachments import AttachmentRepository
from app.repositories.import_drafts import ImportDraftRepository
from app.repositories.payees import PayeeRepository
from app.repositories.rules import RuleRepository
from app.repositories.transactions import TransactionRepository
from app.schemas.imports import (
    CsvMapping,
    ImportBatchSummary,
    ImportCommitCounts,
    ImportCommitResult,
    ImportCommitRow,
    ImportInspectRead,
)
from app.services import payees as payees_service
from app.services import rules as rules_service
from app.services import transactions as transactions_service
from app.services.import_dedup import ClassifiedRow, classify_rows
from app.services.import_parsing import (
    ImportFormat,
    RawTxn,
    detect_format,
    inspect_csv,
    normalise,
    parse_csv,
    parse_ofx,
)

DRAFT_TTL = timedelta(minutes=45)


_ROWS = TypeAdapter(list[ClassifiedRow])
_EXPIRED_MESSAGE = "Import batch not found (it may have expired — re-upload the file)."


@dataclass
class DraftBatch:
    id: UUID
    user_id: UUID
    account_id: UUID
    format: ImportFormat
    rows: list[ClassifiedRow]
    created_at: datetime = field(default_factory=utcnow)

    @classmethod
    def from_draft(cls, draft: ImportDraft) -> DraftBatch:
        return cls(
            id=draft.id,
            user_id=draft.user_id,
            account_id=draft.account_id,
            format=draft.format,  # type: ignore[arg-type]
            rows=_ROWS.validate_python(draft.rows),
            created_at=draft.created_at,
        )


_DEFAULT_ACTION: dict[str, str] = {
    "NEW": "import",
    "NEEDS_REVIEW": "import",
    "DUPLICATE": "skip",
}


def inspect_file(raw: bytes) -> ImportInspectRead:
    """Stage 1 only: identify the format and, for CSV, the column layout.
    Nothing is classified or written — this feeds the mapping step of the
    import screen."""
    fmt = detect_format(raw)
    if fmt == "OFX":
        return ImportInspectRead(format="OFX")

    layout = inspect_csv(raw)
    return ImportInspectRead(
        format="CSV",
        delimiter=layout.delimiter,
        headers=layout.headers,
        sample_rows=layout.sample_rows,
        suggested_mapping=layout.mapping,
    )


def create_preview(
    session: Session,
    user: User,
    *,
    account_id: UUID,
    raw: bytes,
    mapping: CsvMapping | None,
) -> DraftBatch:
    AccountRepository(session).require(user.id, account_id)
    fmt = detect_format(raw)
    # `mapping=None` -> the columns are auto-detected from the header row.
    raw_rows: list[RawTxn] = parse_ofx(raw) if fmt == "OFX" else parse_csv(raw, mapping)

    if not raw_rows:
        raise UnprocessableError("No transactions were found in the file.")

    for i, row in enumerate(raw_rows):
        row.row_id = f"r{i}"

    classified = classify_rows(session, user, account_id, raw_rows)

    payees = PayeeRepository(session).list(user.id)
    payee_by_name = {p.name.strip().upper(): p for p in payees}
    payee_by_id = {p.id: p for p in payees}
    # RULE-3 / RULE-1: loaded once for the whole file, not per row.
    aliases = rules_service.list_aliases(session, user)
    rules = RuleRepository(session).list(user.id, active_only=True)

    for row in classified:
        # RULE-3 first: an alias is an explicit "this bank string is that
        # payee", so it outranks the exact-name guess below.
        alias = rules_service.match_alias(aliases, row.normalised_desc)
        matched_payee = payee_by_id.get(alias.payee_id) if alias else None
        if matched_payee is None:
            matched_payee = payee_by_name.get(row.payee_candidate)

        if matched_payee is not None:
            row.suggested_payee_id = matched_payee.id
            row.suggested_payee_name = matched_payee.name
            if row.classification == "NEW" and matched_payee.default_category_id:
                row.suggested_category_id = matched_payee.default_category_id
                row.category_source = "PAYEE"
        elif row.payee_candidate:
            row.suggested_payee_name = row.payee_candidate

        # RULE-1/2 last, so an explicit rule beats the learned default
        # category a payee happens to carry.
        _apply_rules_to_row(session, user, row, rules)

    drafts = ImportDraftRepository(session)
    drafts.delete_expired(created_before=utcnow() - DRAFT_TTL)
    draft = drafts.add(
        ImportDraft(
            user_id=user.id,
            account_id=account_id,
            format=fmt,
            rows=_ROWS.dump_python(classified, mode="json"),
        )
    )
    session.commit()
    session.refresh(draft)
    return DraftBatch.from_draft(draft)


def _learn_from_correction(
    session: Session, user: User, row: ClassifiedRow, payee_id: UUID | None
) -> None:
    """When the payee the user picked isn't simply the bank's own wording,
    remember the wording as an alias of it, so the next import resolves it."""
    if payee_id is None or not row.payee_candidate:
        return
    payee = PayeeRepository(session).get(user.id, payee_id)
    if payee is None or normalise(payee.name)[1] == row.payee_candidate:
        return
    rules_service.learn_alias(
        session, user, pattern=row.payee_candidate, payee_id=payee_id, source="IMPORT"
    )


def _apply_rules_to_row(session: Session, user: User, row: ClassifiedRow, rules: list) -> None:
    """RULE-1/2 on an import row, before the preview is built.

    A rule's category outranks the payee's learned default: the payee default
    is a guess derived from history, the rule is the user saying what they want.
    """
    if not rules:
        return
    txn_type = TransactionType.INCOME if row.amount > 0 else TransactionType.EXPENSE
    suggestion = rules_service.suggest_for(
        session,
        user,
        amount=row.amount,
        description=row.raw_description,
        payee_name=row.suggested_payee_name or row.payee_candidate,
        txn_type=txn_type,
        rules=rules,
    )
    if suggestion.rule_id is None:
        return

    row.matched_rule_id = suggestion.rule_id
    if suggestion.category_id is not None:
        row.suggested_category_id = suggestion.category_id
        row.category_source = "RULE"
    if suggestion.payee_id is not None:
        row.suggested_payee_id = suggestion.payee_id
        payee = PayeeRepository(session).get(user.id, suggestion.payee_id)
        if payee is not None:
            row.suggested_payee_name = payee.name
    if suggestion.tag_ids:
        row.suggested_tag_ids = list(suggestion.tag_ids)
    row.excluded_by_rule = suggestion.exclude


def _live_draft(
    session: Session, user: User, batch_id: UUID, *, for_update: bool = False
) -> ImportDraft:
    draft = ImportDraftRepository(session).get_live(
        user.id, batch_id, created_after=utcnow() - DRAFT_TTL, for_update=for_update
    )
    if draft is None:
        raise NotFoundError(_EXPIRED_MESSAGE)
    return draft


def get_preview(session: Session, user: User, batch_id: UUID) -> DraftBatch:
    return DraftBatch.from_draft(_live_draft(session, user, batch_id))


def commit_import(
    session: Session, user: User, batch_id: UUID, decisions: list[ImportCommitRow]
) -> ImportCommitResult:
    # Row-locked: a second, concurrent commit of this draft waits, then finds
    # it deleted (404) instead of importing everything twice.
    draft = _live_draft(session, user, batch_id, for_update=True)
    batch = DraftBatch.from_draft(draft)
    decision_by_row = {d.row_id: d for d in decisions}

    repo = TransactionRepository(session)
    imported = 0
    skipped = 0
    reconciled = 0
    payee_categories: dict[UUID, set[UUID]] = defaultdict(set)

    for row in batch.rows:
        decision = decision_by_row.get(row.row_id)
        # A rule that says "exclude" changes the *default* only: the row is
        # still shown in the preview and the user can override it, because a
        # rule silently swallowing a real transaction is exactly the failure
        # mode that makes people stop trusting an importer.
        default_action = "skip" if row.excluded_by_rule else _DEFAULT_ACTION[row.classification]
        action = decision.action if decision else default_action
        if action == "skip":
            skipped += 1
            continue

        if action == "reconcile":
            _reconcile_row(session, user, batch, row, decision)
            reconciled += 1
            continue

        txn_type = TransactionType.INCOME if row.amount > 0 else TransactionType.EXPENSE

        category_id = (
            decision.category_id
            if decision and decision.category_id is not None
            else row.suggested_category_id
        )
        if category_id is not None:
            transactions_service.validate_category_type(session, user, category_id, txn_type)

        if decision and (decision.payee_id or decision.payee_name):
            payee_id = payees_service.resolve_payee(
                session, user, payee_id=decision.payee_id, payee_name=decision.payee_name
            )
            # RULE-3 at import: the user told us what this bank string means.
            _learn_from_correction(session, user, row, payee_id)
        elif row.suggested_payee_id:
            payee_id = row.suggested_payee_id
        elif row.payee_candidate:
            payee_id = payees_service.resolve_payee(
                session, user, payee_id=None, payee_name=row.payee_candidate
            )
        else:
            payee_id = None

        txn = Transaction(
            user_id=user.id,
            account_id=batch.account_id,
            date=row.date,
            amount=row.amount,
            type=txn_type,
            status=TransactionStatus.CLEARED,
            category_id=category_id,
            payee_id=payee_id,
            original_description=row.raw_description,
            external_id=row.external_id,
            fingerprint=row.fingerprint,
            import_batch_id=batch_id,
        )
        repo.add(txn)
        if row.suggested_tag_ids:
            session.flush()  # need txn.id before the tag rows reference it
            repo.replace_tags(txn.id, row.suggested_tag_ids)
        imported += 1

        if payee_id and category_id:
            payee_categories[payee_id].add(category_id)

    ImportDraftRepository(session).delete(draft)
    session.commit()

    payee_repo = PayeeRepository(session)
    learned = False
    for payee_id, category_ids in payee_categories.items():
        if len(category_ids) != 1:
            continue
        (category_id,) = category_ids
        payee = payee_repo.get(user.id, payee_id)
        if payee is not None and payee.default_category_id != category_id:
            payee.default_category_id = category_id
            payee.updated_at = utcnow()
            payee_repo.add(payee)
            learned = True
    if learned:
        session.commit()

    return ImportCommitResult(
        batch_id=batch_id,
        committed=ImportCommitCounts(new=imported, skipped=skipped, reconciled=reconciled),
    )


def _reconcile_row(
    session: Session,
    user: User,
    batch: DraftBatch,
    row: ClassifiedRow,
    decision: ImportCommitRow | None,
) -> None:
    """Doc §6.4: the incoming row *is* an existing (typically hand-entered)
    transaction. Enrich that row with the bank identity instead of inserting
    a duplicate — keep the manual row (its category/splits/note are already
    right), copy over `external_id`/`original_description`/`fingerprint`,
    and mark it `RECONCILED`. Not stamped with `import_batch_id`: it predates
    this import, so undo must never delete it."""
    target_id = (decision.target_transaction_id if decision else None) or row.matched_transaction_id
    if target_id is None:
        raise UnprocessableError(f"Row {row.row_id}: no matched transaction to reconcile with.")

    repo = TransactionRepository(session)
    target = repo.require(user.id, target_id, message=f"Row {row.row_id}: matched transaction not found.")
    if target.account_id != batch.account_id:
        raise UnprocessableError(f"Row {row.row_id}: matched transaction is on a different account.")
    if target.amount != row.amount:
        raise UnprocessableError(f"Row {row.row_id}: matched transaction amount doesn't agree.")
    if target.status == TransactionStatus.RECONCILED:
        raise UnprocessableError(f"Row {row.row_id}: matched transaction is already reconciled.")

    target.external_id = row.external_id
    target.original_description = row.raw_description
    target.fingerprint = row.fingerprint
    target.status = TransactionStatus.RECONCILED
    target.updated_at = utcnow()
    repo.add(target)


def undo_import(session: Session, user: User, batch_id: UUID) -> None:
    deleted = TransactionRepository(session).delete_by_import_batch(user.id, batch_id)
    if deleted == 0:
        raise NotFoundError("Import batch not found.")
    session.flush()  # cascades the rows' attachments
    AttachmentRepository(session).delete_orphan_blobs()
    session.commit()


def list_batches(session: Session, user: User) -> list[ImportBatchSummary]:
    rows = TransactionRepository(session).list_import_batches(user.id)
    return [ImportBatchSummary(**row) for row in rows]
