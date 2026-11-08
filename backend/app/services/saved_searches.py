"""SEARCH-2 — named register filters."""

from uuid import UUID

from sqlmodel import Session

from app.core.errors import ConflictError
from app.models.saved_search import SavedSearch
from app.models.user import User
from app.repositories.saved_searches import SavedSearchRepository
from app.schemas.saved_searches import SavedSearchCreate, SavedSearchUpdate


def _assert_name_free(repo: SavedSearchRepository, user: User, name: str, current: UUID | None):
    existing = repo.get_by_name(user.id, name)
    if existing is not None and existing.id != current:
        raise ConflictError(f"A saved search named {name!r} already exists.")


def list_saved_searches(session: Session, user: User) -> list[SavedSearch]:
    return SavedSearchRepository(session).all(user.id)


def create_saved_search(session: Session, user: User, data: SavedSearchCreate) -> SavedSearch:
    repo = SavedSearchRepository(session)
    _assert_name_free(repo, user, data.name, None)
    search = repo.add(SavedSearch(user_id=user.id, **data.model_dump()))
    session.commit()
    session.refresh(search)
    return search


def update_saved_search(
    session: Session, user: User, search_id: UUID, data: SavedSearchUpdate
) -> SavedSearch:
    repo = SavedSearchRepository(session)
    search = repo.require(user.id, search_id)
    updates = data.model_dump(exclude_unset=True, exclude_none=True)
    if "name" in updates:
        _assert_name_free(repo, user, updates["name"], search.id)
    for field, value in updates.items():
        setattr(search, field, value)
    session.commit()
    session.refresh(search)
    return search


def delete_saved_search(session: Session, user: User, search_id: UUID) -> None:
    repo = SavedSearchRepository(session)
    repo.delete(repo.require(user.id, search_id))
    session.commit()
