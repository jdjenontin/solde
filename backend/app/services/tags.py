from uuid import UUID

from sqlmodel import Session

from app.core.errors import ConflictError
from app.models.tag import Tag
from app.models.user import User
from app.repositories.tags import TagRepository
from app.schemas.tags import TagCreate, TagUpdate


def list_tags(session: Session, user: User, *, search: str | None = None) -> list[Tag]:
    return TagRepository(session).list(user.id, search=search)


def create_tag(session: Session, user: User, data: TagCreate) -> Tag:
    repo = TagRepository(session)
    if repo.get_by_name(user.id, data.name) is not None:
        raise ConflictError(f"A tag named {data.name!r} already exists.")

    tag = Tag(user_id=user.id, name=data.name, color=data.color)
    repo.add(tag)
    session.commit()
    session.refresh(tag)
    return tag


def update_tag(session: Session, user: User, tag_id: UUID, data: TagUpdate) -> Tag:
    repo = TagRepository(session)
    tag = repo.require(user.id, tag_id)

    updates = data.model_dump(exclude_unset=True)
    new_name = updates.get("name")
    if new_name is not None and new_name != tag.name:
        existing = repo.get_by_name(user.id, new_name)
        if existing is not None and existing.id != tag.id:
            raise ConflictError(f"A tag named {new_name!r} already exists.")

    for field, value in updates.items():
        setattr(tag, field, value)
    repo.add(tag)
    session.commit()
    session.refresh(tag)
    return tag


def delete_tag(session: Session, user: User, tag_id: UUID) -> None:
    repo = TagRepository(session)
    tag = repo.require(user.id, tag_id)
    repo.delete(tag)
    session.commit()
