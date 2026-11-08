from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User


def _make_user(session: Session, *, email: str, password: str) -> User:
    user = User(email=email, password_hash=hash_password(password))
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _login(client: TestClient, *, email: str, password: str) -> None:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200


def test_create_and_list_tags(client: TestClient, session: Session) -> None:
    _make_user(session, email="alice@example.com", password="s3cret!")
    _login(client, email="alice@example.com", password="s3cret!")

    response = client.post("/api/v1/tags", json={"name": "vacances", "color": "#00ff00"})
    assert response.status_code == 201
    assert response.json()["name"] == "vacances"

    list_response = client.get("/api/v1/tags")
    assert list_response.status_code == 200
    assert {t["name"] for t in list_response.json()} == {"vacances"}


def test_create_duplicate_tag_name_is_conflict(client: TestClient, session: Session) -> None:
    _make_user(session, email="bob@example.com", password="s3cret!")
    _login(client, email="bob@example.com", password="s3cret!")

    client.post("/api/v1/tags", json={"name": "remboursable"})
    response = client.post("/api/v1/tags", json={"name": "remboursable"})

    assert response.status_code == 409


def test_update_and_delete_tag(client: TestClient, session: Session) -> None:
    _make_user(session, email="carol@example.com", password="s3cret!")
    _login(client, email="carol@example.com", password="s3cret!")

    create_response = client.post("/api/v1/tags", json={"name": "pro"})
    tag_id = create_response.json()["id"]

    update_response = client.patch(f"/api/v1/tags/{tag_id}", json={"name": "professionnel"})
    assert update_response.status_code == 200
    assert update_response.json()["name"] == "professionnel"

    delete_response = client.delete(f"/api/v1/tags/{tag_id}")
    assert delete_response.status_code == 204

    assert tag_id not in {t["id"] for t in client.get("/api/v1/tags").json()}


def test_tags_are_scoped_per_user(client: TestClient, session: Session) -> None:
    _make_user(session, email="dave@example.com", password="s3cret!")
    _login(client, email="dave@example.com", password="s3cret!")
    client.post("/api/v1/tags", json={"name": "perso"})

    _make_user(session, email="erin@example.com", password="s3cret!")
    _login(client, email="erin@example.com", password="s3cret!")

    assert client.get("/api/v1/tags").json() == []
