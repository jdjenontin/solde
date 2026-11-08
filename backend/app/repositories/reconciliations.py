from uuid import UUID

from sqlalchemy import func
from sqlalchemy import select as sa_select

from app.models.reconciliation import Reconciliation
from app.models.transaction import Transaction
from app.repositories.base import ScopedRepository


class ReconciliationRepository(ScopedRepository[Reconciliation]):
    """TXN-4b — statement closes."""

    model = Reconciliation
    label = "Reconciliation"
    default_order = (Reconciliation.statement_date.desc(),)

    def list_for_account(self, user_id: UUID, account_id: UUID) -> list[Reconciliation]:
        return self.all(user_id, Reconciliation.account_id == account_id)

    def latest_for_account(self, user_id: UUID, account_id: UUID) -> Reconciliation | None:
        return self.first(
            user_id, Reconciliation.account_id == account_id, order_by=self.default_order
        )

    def latest_dates(self, user_id: UUID, account_ids: list[UUID]) -> dict:
        """`{account_id: statement_date of its latest close}`."""
        if not account_ids:
            return {}
        rows = self.session.exec(
            sa_select(Reconciliation.account_id, func.max(Reconciliation.statement_date))
            .where(Reconciliation.user_id == user_id, Reconciliation.account_id.in_(account_ids))
            .group_by(Reconciliation.account_id)
        ).all()
        return dict(rows)

    def transaction_counts(self, reconciliation_ids: list[UUID]) -> dict[UUID, int]:
        if not reconciliation_ids:
            return {}
        rows = self.session.exec(
            sa_select(Transaction.reconciliation_id, func.count())
            .where(Transaction.reconciliation_id.in_(reconciliation_ids))
            .group_by(Transaction.reconciliation_id)
        ).all()
        counts = dict.fromkeys(reconciliation_ids, 0)
        for reconciliation_id, count in rows:
            counts[reconciliation_id] = int(count)
        return counts
