from uuid import UUID

from fastapi import Depends, Request, Response
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pwdlib import PasswordHash
from sqlmodel import Session

from app.core.config import settings
from app.core.db import get_session
from app.core.errors import UnauthorizedError
from app.models.user import User
from app.repositories.users import UserRepository

password_hasher = PasswordHash.recommended()

SESSION_MAX_AGE_SECONDS = settings.session_max_age_days * 24 * 3600
_cookie_signer = URLSafeTimedSerializer(settings.secret_key, salt="solde-session")


def hash_password(plain_password: str) -> str:
    return password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    return password_hasher.verify(plain_password, password_hash)


def issue_session_cookie(response: Response, user_id: UUID) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=_cookie_signer.dumps(str(user_id)),
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=settings.session_cookie_name)


def current_user(request: Request, session: Session = Depends(get_session)) -> User:
    token = request.cookies.get(settings.session_cookie_name)
    try:
        user_id = (
            UUID(_cookie_signer.loads(token, max_age=SESSION_MAX_AGE_SECONDS)) if token else None
        )
    except BadSignature:
        user_id = None

    user = UserRepository(session).get_by_id(user_id) if user_id else None
    if user is None or not user.is_active:
        raise UnauthorizedError("Not authenticated.")
    return user
