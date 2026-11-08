"""SEC-1 (CSRF double submit) and SEC-2 (login rate limiting / lockout)."""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.api import auth as auth_api
from app.core.config import settings
from app.core.csrf import CSRF_HEADER_NAME
from app.core.ratelimit import FixedWindowLimiter
from app.core.security import hash_password
from app.models.user import User

_EMAIL = "alice@example.com"
_PASSWORD = "s3cret!"
_LOGIN = "/api/v1/auth/login"


@pytest.fixture()
def user(session: Session) -> User:
    record = User(email=_EMAIL, password_hash=hash_password(_PASSWORD))
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


def _credentials(password: str = _PASSWORD) -> dict[str, str]:
    return {"email": _EMAIL, "password": password}


# --- SEC-1 -------------------------------------------------------------------


def test_safe_request_issues_a_readable_csrf_cookie(raw_client: TestClient) -> None:
    response = raw_client.get("/api/v1/auth/me")

    cookie = response.cookies[settings.csrf_cookie_name]
    assert cookie
    # The SPA has to read it to echo it back, so it must not be HttpOnly.
    set_cookie = next(
        value
        for key, value in response.headers.items()
        if key.lower() == "set-cookie" and value.startswith(settings.csrf_cookie_name)
    )
    assert "httponly" not in set_cookie.lower()


def test_unsafe_request_without_the_header_is_rejected(
    raw_client: TestClient, user: User
) -> None:
    raw_client.get("/api/v1/auth/me")  # seeds the cookie

    response = raw_client.post(_LOGIN, json=_credentials())

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_FAILED"


def test_unsafe_request_with_a_forged_header_is_rejected(
    raw_client: TestClient, user: User
) -> None:
    raw_client.get("/api/v1/auth/me")

    response = raw_client.post(
        _LOGIN, json=_credentials(), headers={CSRF_HEADER_NAME: "not-the-cookie"}
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_FAILED"


def test_unsafe_request_echoing_the_cookie_is_accepted(
    raw_client: TestClient, user: User
) -> None:
    raw_client.get("/api/v1/auth/me")
    token = raw_client.cookies[settings.csrf_cookie_name]

    response = raw_client.post(_LOGIN, json=_credentials(), headers={CSRF_HEADER_NAME: token})

    assert response.status_code == 200


# --- SEC-2 -------------------------------------------------------------------


def test_repeated_bad_passwords_lock_the_account(client: TestClient, user: User) -> None:
    for _ in range(settings.login_max_attempts):
        assert client.post(_LOGIN, json=_credentials("wrong")).status_code == 401

    locked = client.post(_LOGIN, json=_credentials("wrong"))
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "TOO_MANY_REQUESTS"
    assert int(locked.headers["retry-after"]) > 0

    # The lock is on the attempt, not on the password check — the right
    # password is refused too, which is the whole point.
    assert client.post(_LOGIN, json=_credentials()).status_code == 429


def test_a_successful_login_clears_the_failure_count(client: TestClient, user: User) -> None:
    for _ in range(settings.login_max_attempts - 1):
        assert client.post(_LOGIN, json=_credentials("wrong")).status_code == 401

    assert client.post(_LOGIN, json=_credentials()).status_code == 200

    for _ in range(settings.login_max_attempts - 1):
        assert client.post(_LOGIN, json=_credentials("wrong")).status_code == 401


def test_per_ip_request_rate_is_capped(
    client: TestClient, user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Independent of the lockout: even all-valid logins can't be hammered."""
    monkeypatch.setattr(
        auth_api, "_ip_limiter", FixedWindowLimiter(limit=3, window_seconds=60)
    )

    for _ in range(3):
        assert client.post(_LOGIN, json=_credentials()).status_code == 200

    throttled = client.post(_LOGIN, json=_credentials())
    assert throttled.status_code == 429
    assert throttled.json()["error"]["details"]["retry_after_seconds"] > 0
