from uuid import UUID

from sqlalchemy import func
from sqlmodel import Session, select

from app.models.enums import UserRole
from app.models.user import User


class UserRepository:
    """The one repository not scoped by `user_id` — `users` is the identity
    table itself. Never commits; the calling service owns the transaction."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_id(self, user_id: UUID) -> User | None:
        return self.session.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        return self.session.exec(select(User).where(User.email == email)).first()

    def list_all(self) -> list[User]:
        return list(self.session.exec(select(User).order_by(User.created_at)))

    def add(self, user: User) -> User:
        self.session.add(user)
        return user

    def count_active_admins(self) -> int:
        stmt = (
            select(func.count())
            .select_from(User)
            .where(User.role == UserRole.ADMIN, User.is_active.is_(True))
        )
        return self.session.exec(stmt).one()

    def count(self) -> int:
        stmt = select(func.count()).select_from(User)
        count = self.session.exec(stmt).one()
        return count
