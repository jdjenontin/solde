from collections import defaultdict
from datetime import date
from uuid import UUID

from sqlalchemy import select as sa_select
from sqlmodel import Session, select

from app.models._util import utcnow
from app.models.account import Account
from app.models.category import CategoryAllocation
from app.models.transaction import Transaction, TransactionSplit


class BudgetRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_allocation(
        self, user_id: UUID, category_id: UUID, month: date
    ) -> CategoryAllocation | None:
        return self.session.exec(
            select(CategoryAllocation).where(
                CategoryAllocation.user_id == user_id,
                CategoryAllocation.category_id == category_id,
                CategoryAllocation.month == month,
            )
        ).first()

    def upsert_allocation(
        self, user_id: UUID, category_id: UUID, month: date, assigned_amount: int
    ) -> CategoryAllocation:
        row = self.get_allocation(user_id, category_id, month)
        if row is None:
            row = CategoryAllocation(
                user_id=user_id,
                category_id=category_id,
                month=month,
                assigned_amount=assigned_amount,
            )
        else:
            row.assigned_amount = assigned_amount
            row.updated_at = utcnow()
        self.session.add(row)
        return row

    def allocations_up_to(
        self, user_id: UUID, category_ids: list[UUID], month: date
    ) -> dict[tuple[UUID, date], int]:
        """Every allocation row on or before `month`, keyed by (category_id,
        month) — the full history a rollover-enabled category's recurrence
        needs to fold forward (`docs/budget.md` §3.3)."""
        if not category_ids:
            return {}
        rows = self.session.exec(
            select(
                CategoryAllocation.category_id,
                CategoryAllocation.month,
                CategoryAllocation.assigned_amount,
            ).where(
                CategoryAllocation.user_id == user_id,
                CategoryAllocation.category_id.in_(category_ids),
                CategoryAllocation.month <= month,
            )
        ).all()
        return {
            (category_id, alloc_month): int(amount) for category_id, alloc_month, amount in rows
        }

    def activity_up_to(
        self, user_id: UUID, category_ids: list[UUID], month_end: date
    ) -> dict[tuple[UUID, date], int]:
        """Effective-line activity (doc §3.2) per category per month, up to
        and including `month_end` — non-split transactions and split lines
        alike, restricted to on-budget accounts. Grouped in Python (not
        `date_trunc`) to stay portable and simple; ledgers at this app's
        scale make that cheap."""
        if not category_ids:
            return {}

        direct_rows = self.session.exec(
            sa_select(Transaction.category_id, Transaction.date, Transaction.amount)
            .join(Account, Account.id == Transaction.account_id)
            .where(
                Transaction.user_id == user_id,
                Transaction.category_id.in_(category_ids),
                Transaction.is_split.is_(False),
                Transaction.date <= month_end,
                Account.on_budget.is_(True),
            )
        ).all()
        split_rows = self.session.exec(
            sa_select(TransactionSplit.category_id, Transaction.date, TransactionSplit.amount)
            .join(Transaction, Transaction.id == TransactionSplit.transaction_id)
            .join(Account, Account.id == Transaction.account_id)
            .where(
                Transaction.user_id == user_id,
                TransactionSplit.category_id.in_(category_ids),
                Transaction.date <= month_end,
                Account.on_budget.is_(True),
            )
        ).all()

        totals: dict[tuple[UUID, date], int] = defaultdict(int)
        for category_id, txn_date, amount in [*direct_rows, *split_rows]:
            totals[(category_id, txn_date.replace(day=1))] += int(amount)
        return dict(totals)
