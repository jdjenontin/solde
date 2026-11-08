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


def test_create_account_has_opening_balance_as_balance(
    client: TestClient, session: Session
) -> None:
    _make_user(session, email="alice@example.com", password="s3cret!")
    _login(client, email="alice@example.com", password="s3cret!")

    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte courant",
            "type": "CHECKING",
            "opening_balance": 128450,
            "opening_date": "2026-01-01",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Compte courant"
    assert body["balance"] == 128450
    assert body["cleared_balance"] == 128450
    assert body["reconciled_balance"] == 128450
    assert body["on_budget"] is True
    assert body["is_liability"] is False
    assert body["is_active"] is True


def test_list_accounts_filters_by_on_budget_and_type(
    client: TestClient, session: Session
) -> None:
    _make_user(session, email="bob@example.com", password="s3cret!")
    _login(client, email="bob@example.com", password="s3cret!")

    client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte courant",
            "type": "CHECKING",
            "opening_balance": 1000,
            "opening_date": "2026-01-01",
        },
    )
    client.post(
        "/api/v1/accounts",
        json={
            "name": "Carte de crédit",
            "type": "CREDIT_CARD",
            "opening_balance": -5000,
            "opening_date": "2026-01-01",
            "is_liability": True,
            "on_budget": False,
        },
    )

    on_budget_only = client.get("/api/v1/accounts", params={"on_budget": "true"})
    assert on_budget_only.status_code == 200
    names = {a["name"] for a in on_budget_only.json()}
    assert names == {"Compte courant"}

    credit_cards = client.get("/api/v1/accounts", params={"type": "CREDIT_CARD"})
    assert credit_cards.status_code == 200
    assert {a["name"] for a in credit_cards.json()} == {"Carte de crédit"}


def test_receivable_account_round_trips(client: TestClient, session: Session) -> None:
    _make_user(session, email="rita@example.com", password="s3cret!")
    _login(client, email="rita@example.com", password="s3cret!")

    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Elie",
            "type": "RECEIVABLE",
            "opening_balance": 250000,
            "opening_date": "2026-01-01",
            "on_budget": False,
        },
    )
    assert response.status_code == 201
    assert response.json()["type"] == "RECEIVABLE"

    receivables = client.get("/api/v1/accounts", params={"type": "RECEIVABLE"})
    assert receivables.status_code == 200
    assert [(a["name"], a["balance"]) for a in receivables.json()] == [("Elie", 250000)]


def test_archive_account_hides_it_from_active_filter(
    client: TestClient, session: Session
) -> None:
    _make_user(session, email="carol@example.com", password="s3cret!")
    _login(client, email="carol@example.com", password="s3cret!")

    create_response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Livret A",
            "type": "SAVINGS",
            "opening_balance": 200000,
            "opening_date": "2026-01-01",
        },
    )
    account_id = create_response.json()["id"]

    archive_response = client.patch(f"/api/v1/accounts/{account_id}", json={"is_active": False})
    assert archive_response.status_code == 200
    assert archive_response.json()["is_active"] is False

    active_accounts = client.get("/api/v1/accounts", params={"active": "true"})
    assert account_id not in {a["id"] for a in active_accounts.json()}


def test_update_account_edits_fields(client: TestClient, session: Session) -> None:
    _make_user(session, email="dave@example.com", password="s3cret!")
    _login(client, email="dave@example.com", password="s3cret!")

    create_response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte courant",
            "type": "CHECKING",
            "opening_balance": 1000,
            "opening_date": "2026-01-01",
        },
    )
    account_id = create_response.json()["id"]

    update_response = client.patch(
        f"/api/v1/accounts/{account_id}", json={"name": "Compte joint"}
    )
    assert update_response.status_code == 200
    assert update_response.json()["name"] == "Compte joint"


def test_accounts_are_scoped_per_user(client: TestClient, session: Session) -> None:
    _make_user(session, email="erin@example.com", password="s3cret!")
    _login(client, email="erin@example.com", password="s3cret!")
    create_response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte erin",
            "type": "CHECKING",
            "opening_balance": 1000,
            "opening_date": "2026-01-01",
        },
    )
    account_id = create_response.json()["id"]

    _make_user(session, email="frank@example.com", password="s3cret!")
    _login(client, email="frank@example.com", password="s3cret!")

    assert client.get(f"/api/v1/accounts/{account_id}").status_code == 404
    assert account_id not in {a["id"] for a in client.get("/api/v1/accounts").json()}


def test_account_balance_endpoint(client: TestClient, session: Session) -> None:
    _make_user(session, email="gina@example.com", password="s3cret!")
    _login(client, email="gina@example.com", password="s3cret!")

    create_response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte courant",
            "type": "CHECKING",
            "opening_balance": 5000,
            "opening_date": "2026-01-01",
        },
    )
    account_id = create_response.json()["id"]

    response = client.get(f"/api/v1/accounts/{account_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["balance"] == 5000
    assert body["cleared_balance"] == 5000
    assert body["reconciled_balance"] == 5000


def test_accounts_require_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/accounts").status_code == 401
