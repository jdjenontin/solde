"""USR-3c — `PATCH /users/{id}`: admin edits, with the two refusals that keep
an admin from locking the instance out of itself."""

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.user import User


def _make_user(
    session: Session, *, email: str, password: str = "s3cret!", role: UserRole = UserRole.MEMBER
) -> User:
    user = User(email=email, password_hash=hash_password(password), role=role)
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _login(client: TestClient, email: str, password: str = "s3cret!") -> None:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200


def test_admin_can_deactivate_and_reactivate_a_member(client: TestClient, session: Session) -> None:
    _make_user(session, email="admin@example.com", role=UserRole.ADMIN)
    member = _make_user(session, email="member@example.com")
    _login(client, "admin@example.com")

    off = client.patch(f"/api/v1/users/{member.id}", json={"is_active": False})
    assert off.status_code == 200
    assert off.json()["is_active"] is False

    on = client.patch(f"/api/v1/users/{member.id}", json={"is_active": True})
    assert on.status_code == 200
    assert on.json()["is_active"] is True


def test_deactivated_user_is_rejected_on_next_request(
    client: TestClient, raw_client: TestClient, session: Session
) -> None:
    """No session sweep: `current_user` checks `is_active` on every call, so a
    live credential dies the moment the flag flips. The member's session cookie
    rides a second client, so the check is independent of the admin's."""
    _make_user(session, email="admin@example.com", role=UserRole.ADMIN)
    member = _make_user(session, email="member@example.com")

    login = client.post(
        "/api/v1/auth/login", json={"email": "member@example.com", "password": "s3cret!"}
    )
    assert login.status_code == 200
    raw_client.cookies.set("solde_session", client.cookies.get("solde_session"))
    assert raw_client.get("/api/v1/auth/me").status_code == 200
    client.post("/api/v1/auth/logout")

    _login(client, "admin@example.com")
    assert client.patch(f"/api/v1/users/{member.id}", json={"is_active": False}).status_code == 200

    assert raw_client.get("/api/v1/auth/me").status_code == 401
    login_again = client.post(
        "/api/v1/auth/login", json={"email": "member@example.com", "password": "s3cret!"}
    )
    assert login_again.status_code == 401


def test_admin_cannot_deactivate_self(client: TestClient, session: Session) -> None:
    admin = _make_user(session, email="admin@example.com", role=UserRole.ADMIN)
    _make_user(session, email="other-admin@example.com", role=UserRole.ADMIN)
    _login(client, "admin@example.com")

    response = client.patch(f"/api/v1/users/{admin.id}", json={"is_active": False})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNPROCESSABLE"
    assert client.get("/api/v1/auth/me").status_code == 200


def test_last_admin_cannot_be_demoted_or_deactivated(client: TestClient, session: Session) -> None:
    admin = _make_user(session, email="admin@example.com", role=UserRole.ADMIN)
    _make_user(session, email="member@example.com")
    _login(client, "admin@example.com")

    demote = client.patch(f"/api/v1/users/{admin.id}", json={"role": "MEMBER"})
    assert demote.status_code == 422
    assert demote.json()["error"]["details"]["field"] == "role"

    # A deactivated admin does not count: with the second admin switched off,
    # the first is again the last one standing.
    second = _make_user(session, email="second@example.com", role=UserRole.ADMIN)
    assert client.patch(f"/api/v1/users/{second.id}", json={"is_active": False}).status_code == 200
    assert client.patch(f"/api/v1/users/{admin.id}", json={"role": "MEMBER"}).status_code == 422

    # Once the second admin is back, the first may step down.
    assert client.patch(f"/api/v1/users/{second.id}", json={"is_active": True}).status_code == 200
    stepped_down = client.patch(f"/api/v1/users/{admin.id}", json={"role": "MEMBER"})
    assert stepped_down.status_code == 200
    assert stepped_down.json()["role"] == "MEMBER"


def test_admin_can_promote_and_rename(client: TestClient, session: Session) -> None:
    _make_user(session, email="admin@example.com", role=UserRole.ADMIN)
    member = _make_user(session, email="member@example.com")
    _login(client, "admin@example.com")

    response = client.patch(
        f"/api/v1/users/{member.id}", json={"role": "ADMIN", "display_name": "Marie"}
    )

    assert response.status_code == 200
    assert response.json()["role"] == "ADMIN"
    assert response.json()["display_name"] == "Marie"


def test_member_cannot_patch_users(client: TestClient, session: Session) -> None:
    _make_user(session, email="admin@example.com", role=UserRole.ADMIN)
    member = _make_user(session, email="member@example.com")
    _login(client, "member@example.com")

    response = client.patch(f"/api/v1/users/{member.id}", json={"display_name": "x"})

    assert response.status_code == 403


def test_patch_unknown_user_is_404(client: TestClient, session: Session) -> None:
    _make_user(session, email="admin@example.com", role=UserRole.ADMIN)
    _login(client, "admin@example.com")

    response = client.patch(
        "/api/v1/users/00000000-0000-0000-0000-000000000000", json={"is_active": False}
    )

    assert response.status_code == 404
