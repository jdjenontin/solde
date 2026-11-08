"""Aggregate reads for the v2.0 dashboard (DASH-2 net worth, DASH-3 cash flow).

Both are ledger replays, so both pull *monthly sums* and let the service do the
running total in Python — same trade as `BudgetRepository.activity_up_to`:
portable SQL, and cheap at this app's scale.
"""

from collections import defaultdict
from datetime import date
from uuid import UUID

from sqlalchemy import func, or_
from sqlalchemy import select as sa_select
from sqlmodel import Session

from app.models.enums import TransactionType
from app.models.transaction import Transaction, TransactionSplit


class ReportRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def daily_totals_for_accounts(
        self, user_id: UUID, account_ids: list[UUID], *, until: date
    ) -> dict[UUID, list[tuple[date, int]]]:
        """Σ amount per (account, day), ascending by day, for the given
        accounts only, with no lower bound: a net-worth point at t is the
        whole ledger up to t. Day granularity serves both the daily series
        and ACC-7, where a valuation restarts the replay mid-month."""
        if not account_ids:
            return {}
        rows = self.session.exec(
            sa_select(Transaction.account_id, Transaction.date, func.sum(Transaction.amount))
            .where(
                Transaction.user_id == user_id,
                Transaction.account_id.in_(account_ids),
                Transaction.date <= until,
            )
            .group_by(Transaction.account_id, Transaction.date)
            .order_by(Transaction.date)
        ).all()
        by_account: dict[UUID, list[tuple[date, int]]] = {aid: [] for aid in account_ids}
        for account_id, txn_date, amount in rows:
            by_account[account_id].append((txn_date, int(amount)))
        return by_account

    def monthly_totals_by_type(
        self, user_id: UUID, *, date_from: date, date_to: date
    ) -> dict[tuple[date, TransactionType], int]:
        """Σ amount per (month, type) inside the window.

        Transfers are excluded by the caller's reading of the result, not here —
        both legs are returned so a caller that wants them can have them.
        """
        rows = self.session.exec(
            sa_select(Transaction.date, Transaction.type, func.sum(Transaction.amount))
            .where(
                Transaction.user_id == user_id,
                Transaction.date >= date_from,
                Transaction.date <= date_to,
            )
            .group_by(Transaction.date, Transaction.type)
        ).all()

        totals: dict[tuple[date, TransactionType], int] = defaultdict(int)
        for txn_date, txn_type, amount in rows:
            totals[(txn_date.replace(day=1), txn_type)] += int(amount)
        return dict(totals)

    def daily_totals(
        self, user_id: UUID, account_ids: list[UUID], *, date_from: date, date_to: date
    ) -> dict[date, int]:
        """Σ amount per day inside the window, across the given accounts.

        The forecast's ledger component: transactions the user has already
        entered with a *future* date. They are real rows, so they belong in the
        projection on their own date rather than in today's balance.
        """
        if not account_ids:
            return {}
        rows = self.session.exec(
            sa_select(Transaction.date, func.sum(Transaction.amount))
            .where(
                Transaction.user_id == user_id,
                Transaction.account_id.in_(account_ids),
                Transaction.date >= date_from,
                Transaction.date <= date_to,
            )
            .group_by(Transaction.date)
        ).all()
        return {txn_date: int(amount) for txn_date, amount in rows}

    def unscheduled_expense_total(
        self, user_id: UUID, account_ids: list[UUID], *, date_from: date, date_to: date
    ) -> int:
        """Σ of everyday spending in the window — expenses that did **not** come
        from a schedule.

        `scheduled_id IS NULL` is the whole point: the forecast projects
        recurring items from their recurrence, so counting them in the average
        too would charge every bill twice.
        """
        if not account_ids:
            return 0
        row = self.session.exec(
            sa_select(func.sum(Transaction.amount)).where(
                Transaction.user_id == user_id,
                Transaction.account_id.in_(account_ids),
                Transaction.type == TransactionType.EXPENSE,
                Transaction.scheduled_id.is_(None),
                Transaction.date >= date_from,
                Transaction.date <= date_to,
            )
        ).first()
        # A single-column select still yields a Row, and SUM over no rows is
        # NULL — both unwrapped here so the caller gets a plain int.
        return int(row[0]) if row is not None and row[0] is not None else 0

    def recurring_charges(
        self, user_id: UUID, *, schedule_ids: list[UUID], payee_ids: list[UUID]
    ) -> list[tuple[UUID | None, UUID | None, date, int]]:
        """Past charges that belong to a subscription, oldest first.

        Two provenances, because both happen: an occurrence this app posted
        (`scheduled_id`), and the bank's own copy of the same debit arriving
        through the importer, which carries only the payee. Rows come back
        tagged with both so the service can attribute each one exactly once.
        """
        if not schedule_ids and not payee_ids:
            return []
        provenance = []
        if schedule_ids:
            provenance.append(Transaction.scheduled_id.in_(schedule_ids))
        if payee_ids:
            provenance.append(Transaction.payee_id.in_(payee_ids))

        rows = self.session.exec(
            sa_select(
                Transaction.scheduled_id,
                Transaction.payee_id,
                Transaction.date,
                Transaction.amount,
            )
            .where(
                Transaction.user_id == user_id,
                Transaction.type == TransactionType.EXPENSE,
                or_(*provenance),
            )
            .order_by(Transaction.date, Transaction.created_at)
        ).all()
        return [
            (scheduled_id, payee_id, txn_date, int(amount))
            for scheduled_id, payee_id, txn_date, amount in rows
        ]

    # ── v3.1 DASH-6: trends ──────────────────────────────────────────────

    def monthly_totals_by_category(
        self, user_id: UUID, *, date_from: date, date_to: date
    ) -> dict[tuple[UUID, date], int]:
        """Σ amount per (leaf category, month) inside the window — effective
        lines, i.e. non-split rows plus split lines, every account. Transfers
        carry no category and so never appear."""
        direct = self.session.exec(
            sa_select(Transaction.category_id, Transaction.date, Transaction.amount).where(
                Transaction.user_id == user_id,
                Transaction.category_id.is_not(None),
                Transaction.is_split.is_(False),
                Transaction.date >= date_from,
                Transaction.date <= date_to,
            )
        ).all()
        split = self.session.exec(
            sa_select(TransactionSplit.category_id, Transaction.date, TransactionSplit.amount)
            .join(Transaction, Transaction.id == TransactionSplit.transaction_id)
            .where(
                Transaction.user_id == user_id,
                Transaction.date >= date_from,
                Transaction.date <= date_to,
            )
        ).all()
        totals: dict[tuple[UUID, date], int] = defaultdict(int)
        for category_id, txn_date, amount in [*direct, *split]:
            totals[(category_id, txn_date.replace(day=1))] += int(amount)
        return dict(totals)

    def monthly_totals_by_payee(
        self, user_id: UUID, *, date_from: date, date_to: date
    ) -> dict[tuple[UUID, date], int]:
        """Σ amount per (payee, month) inside the window, transfers excluded."""
        rows = self.session.exec(
            sa_select(Transaction.payee_id, Transaction.date, func.sum(Transaction.amount))
            .where(
                Transaction.user_id == user_id,
                Transaction.payee_id.is_not(None),
                Transaction.type != TransactionType.TRANSFER,
                Transaction.date >= date_from,
                Transaction.date <= date_to,
            )
            .group_by(Transaction.payee_id, Transaction.date)
        ).all()
        totals: dict[tuple[UUID, date], int] = defaultdict(int)
        for payee_id, txn_date, amount in rows:
            totals[(payee_id, txn_date.replace(day=1))] += int(amount)
        return dict(totals)
