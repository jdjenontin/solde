"""The command palette's one read across the app."""

from sqlmodel import Session

from app.core.deps import PaginationParams
from app.models.user import User
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.payees import PayeeRepository
from app.schemas.search import SearchRead
from app.schemas.transactions import TransactionFilters
from app.services import transactions as transactions_service


def _ranked(rows: list, q: str, limit: int) -> list:
    """Prefix matches before inner ones, then alphabetical."""
    needle = q.casefold()
    hits = [r for r in rows if needle in r.name.casefold()]
    hits.sort(key=lambda r: (not r.name.casefold().startswith(needle), r.name.casefold()))
    return hits[:limit]


def search(session: Session, user: User, q: str, *, limit: int) -> SearchRead:
    q = q.strip()
    categories = CategoryRepository(session).list(user.id)
    accounts = AccountRepository(session).list(user.id, active=True)
    page = transactions_service.list_transactions(
        session,
        user,
        pagination=PaginationParams(limit=limit, cursor=None),
        filters=TransactionFilters(q=q),
    )
    return SearchRead.model_validate(
        {
            "q": q,
            "categories": [c.model_dump() for c in _ranked(categories, q, limit)],
            "accounts": [a.model_dump() for a in _ranked(accounts, q, limit)],
            "payees": [
                p.model_dump()
                for p in _ranked(PayeeRepository(session).list(user.id, search=q), q, limit)
            ],
            "transactions": transactions_service.to_reads(session, page.transactions),
        }
    )
