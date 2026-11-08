"""SEARCH-2 — saved register filters, validated against the register's own
filter schema."""

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User


def _login(client: TestClient, session: Session, email: str) -> None:
    session.add(User(email=email, password_hash=hash_password("s3cret!")))
    session.commit()
    client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"})


def test_crud_round_trip(client: TestClient, session: Session) -> None:
    _login(client, session, "saved@example.com")
    created = client.post(
        "/api/v1/saved-searches",
        json={"name": "Courses en attente", "filters": {"status": "PENDING", "q": "carrefour"}},
    )
    assert created.status_code == 201, created.text
    search = created.json()
    assert search["filters"] == {"status": "PENDING", "q": "carrefour"}
    # The stored filters are valid `GET /transactions` params as they stand.
    assert client.get("/api/v1/transactions", params=search["filters"]).status_code == 200

    renamed = client.patch(
        f"/api/v1/saved-searches/{search['id']}",
        json={"name": "En attente", "filters": {"status": "PENDING"}},
    )
    assert renamed.json()["name"] == "En attente"
    assert renamed.json()["filters"] == {"status": "PENDING"}
    assert [s["name"] for s in client.get("/api/v1/saved-searches").json()] == ["En attente"]

    assert client.delete(f"/api/v1/saved-searches/{search['id']}").status_code == 204
    assert client.get("/api/v1/saved-searches").json() == []


def test_filters_are_validated_at_write(client: TestClient, session: Session) -> None:
    _login(client, session, "invalid@example.com")
    unknown = client.post(
        "/api/v1/saved-searches", json={"name": "x", "filters": {"colour": "red"}}
    )
    assert unknown.status_code == 400
    bad_value = client.post(
        "/api/v1/saved-searches", json={"name": "x", "filters": {"status": "MAYBE"}}
    )
    assert bad_value.status_code == 400


def test_names_are_unique_per_user(client: TestClient, session: Session) -> None:
    _login(client, session, "unique@example.com")
    body = {"name": "Mensuel", "filters": {}}
    assert client.post("/api/v1/saved-searches", json=body).status_code == 201
    assert client.post("/api/v1/saved-searches", json=body).status_code == 409

    _login(client, session, "other-saved@example.com")
    assert client.post("/api/v1/saved-searches", json=body).status_code == 201
    assert len(client.get("/api/v1/saved-searches").json()) == 1
