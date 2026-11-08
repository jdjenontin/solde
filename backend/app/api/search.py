from fastapi import APIRouter, Query

from app.core.deps import CurrentUser, DbSession
from app.schemas.search import SearchRead
from app.services import search as search_service

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchRead)
def search(
    user: CurrentUser,
    session: DbSession,
    q: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=5, ge=1, le=20),
) -> SearchRead:
    """⌘K — envelopes, accounts, payees and transactions matching `q`."""
    return search_service.search(session, user, q, limit=limit)
