from datetime import date
from uuid import UUID

from sqlalchemy import and_, func, or_
from sqlalchemy import select as sa_select

from app.models.account import Account
from app.models.enums import AccountType, TransactionStatus
from app.models.transaction import Transaction
from app.repositories.base import ScopedRepository


class AccountRepository(ScopedRepository[Account]):
    model = Account
    label = "Account"
    default_order = (Account.name,)

    def list(
        self,
        user_id: UUID,
        *,
        active: bool | None = None,
        on_budget: bool | None = None,
        account_type: AccountType | None = None,
    ) -> list[Account]:
        where = []
        if active is not None:
            where.append(Account.is_active == active)
        if on_budget is not None:
            where.append(Account.on_budget == on_budget)
        if account_type is not None:
            where.append(Account.type == account_type)
        return self.all(user_id, *where)

    def transaction_sums(
        self, user_id: UUID, starts: dict[UUID, date | None], *, as_of: date | None = None
    ) -> dict[UUID, dict[str, int]]:
        """Σ amount per account over `start < date ≤ as_of` (a `None` start is
        the whole history), split into current/cleared/reconciled — the derived
        part of the balance rule; the caller adds the base it starts from.
        Raw SQLAlchemy Core, per the analytics-query convention, and one query
        however many accounts."""
        if not starts:
            return {}
        windows = [
            Transaction.account_id == account_id
            if start is None
            else and_(Transaction.account_id == account_id, Transaction.date > start)
            for account_id, start in starts.items()
        ]
        conditions = [Transaction.user_id == user_id, or_(*windows)]
        if as_of is not None:
            conditions.append(Transaction.date <= as_of)

        rows = self.session.exec(
            sa_select(Transaction.account_id, Transaction.status, func.sum(Transaction.amount))
            .where(*conditions)
            .group_by(Transaction.account_id, Transaction.status)
        ).all()

        by_status: dict[UUID, dict[TransactionStatus, int]] = {aid: {} for aid in starts}
        for account_id, status, total in rows:
            by_status[account_id][status] = int(total)

        result: dict[UUID, dict[str, int]] = {}
        for account_id, sums in by_status.items():
            reconciled = sums.get(TransactionStatus.RECONCILED, 0)
            result[account_id] = {
                "balance": sum(sums.values()),
                "cleared_balance": sums.get(TransactionStatus.CLEARED, 0) + reconciled,
                "reconciled_balance": reconciled,
            }
        return result
