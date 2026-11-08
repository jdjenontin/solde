from typing import Any, ClassVar
from uuid import UUID

from sqlmodel import Session, SQLModel, select

from app.core.errors import NotFoundError


class ScopedRepository[M: SQLModel]:
    """CRUD for a table whose every row belongs to one user. Each read goes
    through `_scoped`, which always filters on `user_id` — the no-cross-user
    rule lives here once instead of in every method. Never commits; the
    calling service owns the unit of work."""

    model: ClassVar[type[Any]]
    #: Used in the 404 message: "Tag not found."
    label: ClassVar[str]
    default_order: ClassVar[tuple[Any, ...]] = ()

    def __init__(self, session: Session) -> None:
        self.session = session

    def _scoped(self, user_id: UUID, *where: Any):
        return select(self.model).where(self.model.user_id == user_id, *where)

    def first(self, user_id: UUID, *where: Any, order_by: tuple[Any, ...] = ()) -> M | None:
        return self.session.exec(self._scoped(user_id, *where).order_by(*order_by)).first()

    def all(self, user_id: UUID, *where: Any, order_by: tuple[Any, ...] | None = None) -> list[M]:
        stmt = self._scoped(user_id, *where).order_by(*(order_by or self.default_order))
        return list(self.session.exec(stmt))

    def get(self, user_id: UUID, id_: UUID) -> M | None:
        return self.first(user_id, self.model.id == id_)

    def require(self, user_id: UUID, id_: UUID, *, message: str | None = None) -> M:
        row = self.get(user_id, id_)
        if row is None:
            raise NotFoundError(message or f"{self.label} not found.")
        return row

    def add(self, row: M) -> M:
        self.session.add(row)
        return row

    def delete(self, row: M) -> None:
        self.session.delete(row)
