from uuid import UUID

from app.models.payee import Payee
from app.repositories.base import ScopedRepository


class PayeeRepository(ScopedRepository[Payee]):
    """No `DELETE /payees/{id}`: payees are referenced by ledger history, so
    `delete` is only reachable through a merge, after the caller has repointed
    those references."""

    model = Payee
    label = "Payee"
    default_order = (Payee.name,)

    def get_by_name(self, user_id: UUID, name: str) -> Payee | None:
        return self.first(user_id, Payee.name == name)

    def list(self, user_id: UUID, *, search: str | None = None) -> list[Payee]:
        return self.all(user_id, *([Payee.name.ilike(f"%{search}%")] if search else []))
