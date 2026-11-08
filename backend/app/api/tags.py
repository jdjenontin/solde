from uuid import UUID

from fastapi import APIRouter, Query

from app.core.deps import CurrentUser, DbSession
from app.schemas.tags import TagCreate, TagRead, TagUpdate
from app.services import tags as tags_service

router = APIRouter(prefix="/tags", tags=["tags"])


@router.get("", response_model=list[TagRead])
def list_tags(
    user: CurrentUser,
    session: DbSession,
    search: str | None = Query(default=None),
) -> list[TagRead]:
    tags = tags_service.list_tags(session, user, search=search)
    return [TagRead.model_validate(t, from_attributes=True) for t in tags]


@router.post("", response_model=TagRead, status_code=201)
def create_tag(
    body: TagCreate,
    user: CurrentUser,
    session: DbSession,
) -> TagRead:
    tag = tags_service.create_tag(session, user, body)
    return TagRead.model_validate(tag, from_attributes=True)


@router.patch("/{tag_id}", response_model=TagRead)
def update_tag(
    tag_id: UUID,
    body: TagUpdate,
    user: CurrentUser,
    session: DbSession,
) -> TagRead:
    tag = tags_service.update_tag(session, user, tag_id, body)
    return TagRead.model_validate(tag, from_attributes=True)


@router.delete("/{tag_id}", status_code=204)
def delete_tag(
    tag_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> None:
    tags_service.delete_tag(session, user, tag_id)
