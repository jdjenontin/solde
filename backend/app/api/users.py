from uuid import UUID

from fastapi import APIRouter

from app.core.deps import AdminUser, DbSession
from app.repositories.users import UserRepository
from app.schemas.auth import UserCreate, UserRead, UserUpdate
from app.services import auth as auth_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserRead])
def list_users(
    _actor: AdminUser,
    session: DbSession,
) -> list[UserRead]:
    users = UserRepository(session).list_all()
    return [UserRead.model_validate(u, from_attributes=True) for u in users]


@router.post("", response_model=UserRead, status_code=201)
def create_user(
    body: UserCreate,
    actor: AdminUser,
    session: DbSession,
) -> UserRead:
    user = auth_service.create_user(session, actor, body)
    return UserRead.model_validate(user, from_attributes=True)


@router.patch("/{user_id}", response_model=UserRead)
def update_user(
    user_id: UUID,
    body: UserUpdate,
    actor: AdminUser,
    session: DbSession,
) -> UserRead:
    user = auth_service.update_user(session, actor, user_id, body)
    return UserRead.model_validate(user, from_attributes=True)
