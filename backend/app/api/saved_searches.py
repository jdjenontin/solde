from uuid import UUID

from fastapi import APIRouter

from app.core.deps import CurrentUser, DbSession
from app.schemas.saved_searches import SavedSearchCreate, SavedSearchRead, SavedSearchUpdate
from app.services import saved_searches as saved_searches_service

router = APIRouter(prefix="/saved-searches", tags=["saved searches"])


def _read(search) -> SavedSearchRead:
    return SavedSearchRead.model_validate(search, from_attributes=True)


@router.get("", response_model=list[SavedSearchRead])
def list_saved_searches(user: CurrentUser, session: DbSession) -> list[SavedSearchRead]:
    return [_read(s) for s in saved_searches_service.list_saved_searches(session, user)]


@router.post("", response_model=SavedSearchRead, status_code=201)
def create_saved_search(
    body: SavedSearchCreate, user: CurrentUser, session: DbSession
) -> SavedSearchRead:
    return _read(saved_searches_service.create_saved_search(session, user, body))


@router.patch("/{search_id}", response_model=SavedSearchRead)
def update_saved_search(
    search_id: UUID, body: SavedSearchUpdate, user: CurrentUser, session: DbSession
) -> SavedSearchRead:
    return _read(saved_searches_service.update_saved_search(session, user, search_id, body))


@router.delete("/{search_id}", status_code=204)
def delete_saved_search(search_id: UUID, user: CurrentUser, session: DbSession) -> None:
    saved_searches_service.delete_saved_search(session, user, search_id)
