from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.user import User


def _make_user(
    session: Session, *, email: str, password: str, role: UserRole = UserRole.MEMBER
) -> User:
    user = User(email=email, password_hash=hash_password(password), role=role)
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def test_migrations_apply_cleanly(session: Session) -> None:
    """The `_migrated_db` autouse fixture having run without error, against
    a fresh testcontainers Postgres, is the proof this passes."""
    assert session.exec(select(User)).all() == []


def test_login_success_sets_session_cookie(client: TestClient, session: Session) -> None:
    _make_user(session, email="alice@example.com", password="correct-horse")

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "correct-horse"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "alice@example.com"
    assert client.cookies.get("solde_session") is not None


def test_login_wrong_password_is_unauthorized(client: TestClient, session: Session) -> None:
    _make_user(session, email="bob@example.com", password="correct-horse")

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_login_unknown_email_is_unauthorized(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "whatever"},
    )
    assert response.status_code == 401


def test_me_requires_authentication(client: TestClient) -> None:
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_me_returns_current_user_after_login(client: TestClient, session: Session) -> None:
    _make_user(session, email="carol@example.com", password="s3cret!")
    client.post("/api/v1/auth/login", json={"email": "carol@example.com", "password": "s3cret!"})

    response = client.get("/api/v1/auth/me")

    assert response.status_code == 200
    assert response.json()["email"] == "carol@example.com"


def test_logout_clears_session(client: TestClient, session: Session) -> None:
    _make_user(session, email="dave@example.com", password="s3cret!")
    client.post("/api/v1/auth/login", json={"email": "dave@example.com", "password": "s3cret!"})
    assert client.get("/api/v1/auth/me").status_code == 200

    logout_response = client.post("/api/v1/auth/logout")
    assert logout_response.status_code == 204

    assert client.get("/api/v1/auth/me").status_code == 401


def test_non_admin_cannot_list_users(client: TestClient, session: Session) -> None:
    """User isolation smoke test: `users` is the one table not scoped by a
    `user_id` FK, so isolation here means the admin-only guard, not a
    per-row `user_id` filter (no other user-owned resource exists yet)."""
    _make_user(session, email="member@example.com", password="s3cret!", role=UserRole.MEMBER)
    client.post(
        "/api/v1/auth/login", json={"email": "member@example.com", "password": "s3cret!"}
    )

    response = client.get("/api/v1/users")

    assert response.status_code == 403


def test_admin_can_list_and_create_users(client: TestClient, session: Session) -> None:
    _make_user(session, email="admin2@example.com", password="s3cret!", role=UserRole.ADMIN)
    client.post(
        "/api/v1/auth/login", json={"email": "admin2@example.com", "password": "s3cret!"}
    )

    create_response = client.post(
        "/api/v1/users",
        json={"email": "invitee@example.com", "password": "s3cret!!"},
    )
    assert create_response.status_code == 201
    assert create_response.json()["role"] == "MEMBER"

    list_response = client.get("/api/v1/users")
    assert list_response.status_code == 200
    emails = {u["email"] for u in list_response.json()}
    assert {"admin2@example.com", "invitee@example.com"} <= emails
