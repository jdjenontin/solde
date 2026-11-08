from uuid import UUID

from app.models.tag import Tag
from app.repositories.base import ScopedRepository


class TagRepository(ScopedRepository[Tag]):
    model = Tag
    label = "Tag"
    default_order = (Tag.name,)

    def get_by_name(self, user_id: UUID, name: str) -> Tag | None:
        return self.first(user_id, Tag.name == name)

    def list(self, user_id: UUID, *, search: str | None = None) -> list[Tag]:
        return self.all(user_id, *([Tag.name.ilike(f"%{search}%")] if search else []))
