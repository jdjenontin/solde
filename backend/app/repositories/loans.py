from uuid import UUID

from app.models.loan import LoanDetails
from app.repositories.base import ScopedRepository


class LoanRepository(ScopedRepository[LoanDetails]):
    """ACC-8 — loan terms, one row per LOAN account, keyed by the account."""

    model = LoanDetails
    label = "Loan"

    def get(self, user_id: UUID, account_id: UUID) -> LoanDetails | None:
        return self.first(user_id, LoanDetails.account_id == account_id)

    def list_all(self, user_id: UUID) -> list[LoanDetails]:
        return self.all(user_id)
