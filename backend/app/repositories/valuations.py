from datetime import date
from uuid import UUID

from sqlmodel import select

from app.core.clock import today
from app.models.valuation import AccountValuation
from app.repositories.base import ScopedRepository


class ValuationRepository(ScopedRepository[AccountValuation]):
    """ACC-7 — account valuations."""

    model = AccountValuation
    label = "Valuation"
    default_order = (AccountValuation.date.desc(),)

    def get_by_date(self, user_id: UUID, account_id: UUID, on: date) -> AccountValuation | None:
        return self.first(
            user_id, AccountValuation.account_id == account_id, AccountValuation.date == on
        )

    def list_for_account(self, user_id: UUID, account_id: UUID) -> list[AccountValuation]:
        return self.all(user_id, AccountValuation.account_id == account_id)

    def list_for_accounts(
        self, user_id: UUID, account_ids: list[UUID], *, until: date | None = None
    ) -> dict[UUID, list[AccountValuation]]:
        """Every valuation of the given accounts (dated ≤ `until`, and never
        after today), oldest first per account — the one read behind every
        balance. A valuation is a fact: one dated in the future hasn't happened,
        so no balance, running balance or net-worth point may start from it."""
        if not account_ids:
            return {}
        now = today()
        conditions = [
            AccountValuation.user_id == user_id,
            AccountValuation.account_id.in_(account_ids),
            AccountValuation.date <= (now if until is None else min(until, now)),
        ]
        rows = self.session.exec(
            select(AccountValuation).where(*conditions).order_by(AccountValuation.date)
        ).all()
        by_account: dict[UUID, list[AccountValuation]] = {}
        for row in rows:
            by_account.setdefault(row.account_id, []).append(row)
        return by_account

    def latest_before(
        self, user_id: UUID, account_ids: list[UUID], *, as_of: date | None = None
    ) -> dict[UUID, AccountValuation]:
        """The latest valuation per account dated ≤ `as_of` (today when
        `as_of` is None) — the starting point of the balance rule."""
        latest: dict[UUID, AccountValuation] = {}
        for account_id, rows in self.list_for_accounts(user_id, account_ids, until=as_of).items():
            latest[account_id] = rows[-1]
        return latest
