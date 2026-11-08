"""The dependencies every router takes, as `Annotated` aliases so a route
signature reads `user: CurrentUser, session: DbSession`."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query
from sqlmodel import Session

from app.core.db import get_session
from app.core.errors import ForbiddenError
from app.core.security import current_user
from app.models.enums import UserRole
from app.models.user import User

DbSession = Annotated[Session, Depends(get_session)]
CurrentUser = Annotated[User, Depends(current_user)]


def _admin_user(user: CurrentUser) -> User:
    if user.role != UserRole.ADMIN:
        raise ForbiddenError("Admin access required.")
    return user


AdminUser = Annotated[User, Depends(_admin_user)]


@dataclass
class PaginationParams:
    limit: int
    cursor: str | None


def _pagination_params(
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None),
) -> PaginationParams:
    return PaginationParams(limit=limit, cursor=cursor)


Pagination = Annotated[PaginationParams, Depends(_pagination_params)]
