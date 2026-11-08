from fastapi import APIRouter, Depends, Request, Response

from app.core.config import settings
from app.core.deps import CurrentUser, DbSession
from app.core.errors import UnauthorizedError
from app.core.ratelimit import FixedWindowLimiter, LoginLockout, raise_too_many_requests
from app.core.security import clear_session_cookie, issue_session_cookie
from app.schemas.auth import LoginRequest, ProfileUpdate, UserRead
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])

# SEC-2. Module-level so the counters live for the process, not the request.
_ip_limiter = FixedWindowLimiter(
    limit=settings.auth_rate_limit, window_seconds=settings.auth_rate_limit_window_seconds
)
_login_lockout = LoginLockout(
    max_attempts=settings.login_max_attempts, lockout_seconds=settings.login_lockout_seconds
)


def _client_ip(request: Request) -> str:
    """Solde is self-hosted behind the operator's own reverse proxy, so
    `X-Forwarded-For`'s first hop is trustworthy here in a way it wouldn't be on
    the open internet. Falling back to the socket address covers a direct bind."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def auth_rate_limit(request: Request) -> None:
    """Per-IP ceiling on every `/auth` call — applied before the handler so a
    flood never reaches the password hasher."""
    retry_after = _ip_limiter.hit(_client_ip(request))
    if retry_after is not None:
        raise_too_many_requests(retry_after, "Too many authentication attempts.")


@router.post("/login", response_model=UserRead, dependencies=[Depends(auth_rate_limit)])
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: DbSession,
) -> UserRead:
    # Locking the account alone would let an attacker lock a victim out from
    # anywhere, so the lock is keyed by email *and* by source IP; either being
    # locked blocks the attempt, and only that key's own failures unlock it.
    account_key = body.email.strip().lower()
    ip_key = f"ip:{_client_ip(request)}"
    for key in (account_key, ip_key):
        retry_after = _login_lockout.retry_after(key)
        if retry_after is not None:
            raise_too_many_requests(retry_after, "Too many failed login attempts. Try again later.")

    try:
        user = auth_service.login(session, body.email, body.password)
    except UnauthorizedError:
        _login_lockout.record_failure(account_key)
        _login_lockout.record_failure(ip_key)
        raise

    _login_lockout.reset(account_key)
    _login_lockout.reset(ip_key)
    issue_session_cookie(response, user.id)
    return UserRead.model_validate(user, from_attributes=True)


@router.post("/logout", status_code=204)
def logout(response: Response) -> None:
    clear_session_cookie(response)


@router.get("/me", response_model=UserRead)
def me(user: CurrentUser) -> UserRead:
    return UserRead.model_validate(user, from_attributes=True)


@router.patch("/me", response_model=UserRead)
def update_me(body: ProfileUpdate, user: CurrentUser, session: DbSession) -> UserRead:
    """ "Mon compte": display name, and a password change (current one required)."""
    return UserRead.model_validate(
        auth_service.update_profile(session, user, body), from_attributes=True
    )
