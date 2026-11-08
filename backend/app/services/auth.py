from uuid import UUID

from sqlmodel import Session

from app.core.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    UnprocessableError,
)
from app.core.security import hash_password, verify_password
from app.models._util import utcnow
from app.models.enums import UserRole
from app.models.user import User
from app.repositories.users import UserRepository
from app.schemas.auth import ProfileUpdate, UserCreate, UserUpdate
from app.services.categories import seed_default_categories


def login(session: Session, email: str, password: str) -> User:
    user = UserRepository(session).get_by_email(email)
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise UnauthorizedError("Invalid email or password.")
    return user


def update_profile(session: Session, user: User, data: ProfileUpdate) -> User:
    if "display_name" in data.model_fields_set:
        user.display_name = data.display_name
    if data.new_password is not None:
        if not data.current_password or not verify_password(data.current_password, user.password_hash):
            raise UnprocessableError(
                "The current password is wrong.", details={"field": "current_password"}
            )
        user.password_hash = hash_password(data.new_password)
    user.updated_at = utcnow()
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def create_user(session: Session, actor: User, data: UserCreate) -> User:
    if actor.role != UserRole.ADMIN:
        raise ForbiddenError("Only an admin can create users.")

    users = UserRepository(session)
    if users.get_by_email(data.email) is not None:
        raise ConflictError(f"A user with email {data.email!r} already exists.")

    user = User(
        email=data.email,
        password_hash=hash_password(data.password),
        display_name=data.display_name,
        role=data.role,
    )
    users.add(user)
    session.flush()  # need user.id to seed categories, before the one commit below
    seed_default_categories(session, user)
    session.commit()
    session.refresh(user)
    return user


def update_user(session: Session, actor: User, user_id: UUID, data: UserUpdate) -> User:
    """USR-3c. Deactivation takes effect on the target's next request —
    `core/security.current_user` rejects an inactive user, so there is no
    session table to sweep. Two edits are refused because they would leave
    nobody able to undo them: deactivating yourself, and demoting or
    deactivating the last active admin."""
    if actor.role != UserRole.ADMIN:
        raise ForbiddenError("Only an admin can edit users.")

    users = UserRepository(session)
    user = users.get_by_id(user_id)
    if user is None:
        raise NotFoundError("User not found.")

    if data.is_active is False and user.id == actor.id:
        raise UnprocessableError(
            "You cannot deactivate your own account.", details={"field": "is_active"}
        )

    loses_admin = (data.role is not None and data.role != UserRole.ADMIN) or (
        data.is_active is False
    )
    if user.role == UserRole.ADMIN and loses_admin and users.count_active_admins() <= 1:
        raise UnprocessableError(
            "The last active admin cannot be demoted or deactivated.",
            details={"field": "role" if data.role is not None else "is_active"},
        )

    if data.display_name is not None:
        user.display_name = data.display_name
    if data.role is not None:
        user.role = data.role
    if data.is_active is not None:
        user.is_active = data.is_active
    user.updated_at = utcnow()

    session.commit()
    session.refresh(user)
    return user
