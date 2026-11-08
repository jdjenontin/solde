from collections import defaultdict
from datetime import date
from uuid import UUID

from sqlalchemy import String, case, cast, func
from sqlalchemy import select as sa_select
from sqlalchemy import update as sa_update
from sqlmodel import and_, or_, select

from app.models._util import utcnow
from app.models.enums import TransactionStatus, TransactionType
from app.models.payee import Payee
from app.models.tag import TransactionTag
from app.models.transaction import Transaction, TransactionSplit
from app.repositories.base import ScopedRepository


class TransactionRepository(ScopedRepository[Transaction]):
    model = Transaction
    label = "Transaction"

    def list(
        self,
        user_id: UUID,
        *,
        account_id: UUID | None = None,
        category_id: UUID | None = None,
        payee_id: UUID | None = None,
        tag_id: UUID | None = None,
        status: TransactionStatus | None = None,
        type_: TransactionType | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        amount_min: int | None = None,
        amount_max: int | None = None,
        q: str | None = None,
        has_split: bool | None = None,
        after: tuple[date, UUID] | None = None,
        limit: int,
    ) -> list[Transaction]:
        stmt = select(Transaction).where(Transaction.user_id == user_id)
        if account_id is not None:
            stmt = stmt.where(Transaction.account_id == account_id)
        if category_id is not None:
            # A split row's own `category_id` is null: its lines carry the
            # categories, and the envelope's activity counts them.
            split_lines = select(TransactionSplit.transaction_id).where(
                TransactionSplit.category_id == category_id
            )
            stmt = stmt.where(
                or_(Transaction.category_id == category_id, Transaction.id.in_(split_lines))
            )
        if payee_id is not None:
            stmt = stmt.where(Transaction.payee_id == payee_id)
        if status is not None:
            stmt = stmt.where(Transaction.status == status)
        if type_ is not None:
            stmt = stmt.where(Transaction.type == type_)
        if date_from is not None:
            stmt = stmt.where(Transaction.date >= date_from)
        if date_to is not None:
            stmt = stmt.where(Transaction.date <= date_to)
        if amount_min is not None:
            stmt = stmt.where(Transaction.amount >= amount_min)
        if amount_max is not None:
            stmt = stmt.where(Transaction.amount <= amount_max)
        if has_split is not None:
            stmt = stmt.where(Transaction.is_split == has_split)
        if tag_id is not None:
            stmt = stmt.join(TransactionTag, TransactionTag.transaction_id == Transaction.id).where(
                TransactionTag.tag_id == tag_id
            )
        if q:
            pattern = f"%{q}%"
            stmt = stmt.outerjoin(Payee, Payee.id == Transaction.payee_id).where(
                or_(
                    Transaction.description.ilike(pattern),
                    Transaction.note.ilike(pattern),
                    Payee.name.ilike(pattern),
                )
            )
        if after is not None:
            after_date, after_id = after
            stmt = stmt.where(
                or_(
                    Transaction.date < after_date,
                    and_(Transaction.date == after_date, Transaction.id < after_id),
                )
            )
        stmt = stmt.order_by(Transaction.date.desc(), Transaction.id.desc()).limit(limit)
        return list(self.session.exec(stmt))

    def list_for_rule_apply(
        self,
        user_id: UUID,
        *,
        account_id: UUID | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> list[Transaction]:
        """RULE-2's retroactive run. Unpaginated on purpose — the caller asked
        to rewrite a filtered slice of history in one atomic pass, and a cursor
        would let rules apply to half of it."""
        stmt = select(Transaction).where(Transaction.user_id == user_id)
        if account_id is not None:
            stmt = stmt.where(Transaction.account_id == account_id)
        if date_from is not None:
            stmt = stmt.where(Transaction.date >= date_from)
        if date_to is not None:
            stmt = stmt.where(Transaction.date <= date_to)
        return list(self.session.exec(stmt.order_by(Transaction.date, Transaction.id)))

    def last_import_per_account(self, user_id: UUID, account_ids: list[UUID]) -> dict:
        """`{account_id: when its latest imported row was committed}`."""
        if not account_ids:
            return {}
        rows = self.session.exec(
            sa_select(Transaction.account_id, func.max(Transaction.created_at))
            .where(
                Transaction.user_id == user_id,
                Transaction.account_id.in_(account_ids),
                Transaction.import_batch_id.is_not(None),
            )
            .group_by(Transaction.account_id)
        ).all()
        return dict(rows)

    def flows(self, user_id: UUID, account_id: UUID, *, date_from: date, date_to: date) -> dict:
        """Σ amount by type over `[date_from, date_to]`, transfers split by
        direction: `{"INCOME": …, "EXPENSE": …, "TRANSFER_IN": …, "TRANSFER_OUT": …}`."""
        direction = case(
            (Transaction.type != TransactionType.TRANSFER, cast(Transaction.type, String)),
            (Transaction.amount > 0, "TRANSFER_IN"),
            else_="TRANSFER_OUT",
        )
        rows = self.session.exec(
            sa_select(direction, func.sum(Transaction.amount))
            .where(
                Transaction.user_id == user_id,
                Transaction.account_id == account_id,
                Transaction.date >= date_from,
                Transaction.date <= date_to,
            )
            .group_by(direction)
        ).all()
        return {kind: int(total) for kind, total in rows}

    def payee_usage(self, user_id: UUID, payee_ids: list[UUID]) -> dict[UUID, tuple[int, date]]:
        """`{payee_id: (row count, latest date)}` — one query for a list."""
        if not payee_ids:
            return {}
        rows = self.session.exec(
            sa_select(Transaction.payee_id, func.count(), func.max(Transaction.date))
            .where(Transaction.user_id == user_id, Transaction.payee_id.in_(payee_ids))
            .group_by(Transaction.payee_id)
        ).all()
        return {payee_id: (int(count), last) for payee_id, count, last in rows}

    def ledger_points(self, user_id: UUID, account_id: UUID) -> list[tuple[date, UUID, int]]:
        """`(date, id, amount)` for every row of the account in register order —
        what a running balance is a prefix sum over."""
        rows = self.session.exec(
            sa_select(Transaction.date, Transaction.id, Transaction.amount)
            .where(Transaction.user_id == user_id, Transaction.account_id == account_id)
            .order_by(Transaction.date, Transaction.id)
        ).all()
        return [(day, txn_id, int(amount)) for day, txn_id, amount in rows]

    def repoint_payee(self, user_id: UUID, source_ids: list[UUID], target_id: UUID) -> int:
        """Move every transaction on `source_ids` onto `target_id`, returning
        the row count. One UPDATE rather than a per-row ORM loop: a merge of a
        long-lived payee can touch thousands of rows, and nothing here needs
        the loaded objects.

        `synchronize_session=False` leaves already-loaded `Transaction`
        instances in the identity map stale — safe because the merge service
        commits immediately after and doesn't read them back."""
        if not source_ids:
            return 0
        result = self.session.exec(
            sa_update(Transaction)
            .where(Transaction.user_id == user_id, Transaction.payee_id.in_(source_ids))
            .values(payee_id=target_id, updated_at=utcnow())
            .execution_options(synchronize_session=False)
        )
        return result.rowcount

    def splits_for(self, transaction_ids: list[UUID]) -> dict[UUID, list[TransactionSplit]]:
        if not transaction_ids:
            return {}
        rows = self.session.exec(
            select(TransactionSplit).where(TransactionSplit.transaction_id.in_(transaction_ids))
        ).all()
        grouped: dict[UUID, list[TransactionSplit]] = defaultdict(list)
        for row in rows:
            grouped[row.transaction_id].append(row)
        return grouped

    def tag_ids_for(self, transaction_ids: list[UUID]) -> dict[UUID, list[UUID]]:
        if not transaction_ids:
            return {}
        rows = self.session.exec(
            select(TransactionTag.transaction_id, TransactionTag.tag_id).where(
                TransactionTag.transaction_id.in_(transaction_ids)
            )
        ).all()
        grouped: dict[UUID, list[UUID]] = defaultdict(list)
        for transaction_id, tag_id in rows:
            grouped[transaction_id].append(tag_id)
        return grouped

    def replace_splits(self, transaction_id: UUID, splits: list[TransactionSplit]) -> None:
        existing = self.session.exec(
            select(TransactionSplit).where(TransactionSplit.transaction_id == transaction_id)
        ).all()
        for row in existing:
            self.session.delete(row)
        self.session.flush()
        for split in splits:
            self.session.add(split)

    def replace_tags(self, transaction_id: UUID, tag_ids: list[UUID]) -> None:
        existing = self.session.exec(
            select(TransactionTag).where(TransactionTag.transaction_id == transaction_id)
        ).all()
        for row in existing:
            self.session.delete(row)
        self.session.flush()
        for tag_id in tag_ids:
            self.session.add(TransactionTag(transaction_id=transaction_id, tag_id=tag_id))

    def get_transfer_legs(self, user_id: UUID, transfer_group_id: UUID) -> list[Transaction]:
        return self.all(user_id, Transaction.transfer_group_id == transfer_group_id)

    def list_for_dedup(
        self, user_id: UUID, account_id: UUID, date_from: date, date_to: date
    ) -> list[Transaction]:
        """Stored transactions in the account's date window (± margin,
        applied by the caller), for fingerprint multiset/fuzzy matching
        during import — bounded so dedup stays fast on large ledgers."""
        return list(
            self.session.exec(
                select(Transaction).where(
                    Transaction.user_id == user_id,
                    Transaction.account_id == account_id,
                    Transaction.date >= date_from,
                    Transaction.date <= date_to,
                    # Transfer legs are never bank-statement dedup/reconcile
                    # candidates — excluding them matters now that matching
                    # considers every stored transaction, not just imports.
                    Transaction.type != TransactionType.TRANSFER,
                )
            )
        )

    # ── TXN-4b: statement reconciliation ────────────────────────────────

    def sum_amounts(
        self,
        user_id: UUID,
        account_id: UUID,
        *,
        statuses: tuple[TransactionStatus, ...] | None = None,
        date_after: date | None = None,
        date_to: date | None = None,
    ) -> int:
        """Σ amount over one account's rows, optionally restricted by status
        and to the window `date_after < date ≤ date_to`. The building block
        of `reconciled_balance` (statuses = RECONCILED) and of the
        valuation-corrected balance rule (date_after = the valuation date)."""
        conditions = [Transaction.user_id == user_id, Transaction.account_id == account_id]
        if statuses is not None:
            conditions.append(Transaction.status.in_(statuses))
        if date_after is not None:
            conditions.append(Transaction.date > date_after)
        if date_to is not None:
            conditions.append(Transaction.date <= date_to)
        total = self.session.exec(
            sa_select(func.coalesce(func.sum(Transaction.amount), 0)).where(*conditions)
        ).scalar_one()
        return int(total)

    def list_unreconciled(
        self, user_id: UUID, account_id: UUID, *, date_to: date
    ) -> list[Transaction]:
        """Every row not yet reconciled and dated on or before the statement —
        pending included, since a bank statement doesn't care about our status."""
        return self.all(
            user_id,
            Transaction.account_id == account_id,
            Transaction.status != TransactionStatus.RECONCILED,
            Transaction.date <= date_to,
            order_by=(Transaction.date, Transaction.created_at),
        )

    def get_many(self, user_id: UUID, transaction_ids: list[UUID]) -> list[Transaction]:
        if not transaction_ids:
            return []
        return self.all(user_id, Transaction.id.in_(transaction_ids))

    def list_by_reconciliation(self, user_id: UUID, reconciliation_id: UUID) -> list[Transaction]:
        return self.all(user_id, Transaction.reconciliation_id == reconciliation_id)

    def delete_by_import_batch(self, user_id: UUID, import_batch_id: UUID) -> int:
        rows = self.all(user_id, Transaction.import_batch_id == import_batch_id)
        for row in rows:
            self.session.delete(row)
        return len(rows)

    def list_import_batches(self, user_id: UUID) -> list[dict]:
        rows = self.session.exec(
            sa_select(
                Transaction.import_batch_id,
                Transaction.account_id,
                func.count(Transaction.id),
                func.min(Transaction.date),
                func.max(Transaction.date),
                func.max(Transaction.created_at),
            )
            .where(Transaction.user_id == user_id, Transaction.import_batch_id.is_not(None))
            .group_by(Transaction.import_batch_id, Transaction.account_id)
            .order_by(func.max(Transaction.created_at).desc())
        ).all()
        return [
            {
                "batch_id": batch_id,
                "account_id": account_id,
                "count": count,
                "date_from": date_from,
                "date_to": date_to,
                "imported_at": imported_at,
            }
            for batch_id, account_id, count, date_from, date_to, imported_at in rows
        ]
