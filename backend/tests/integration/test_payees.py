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


def _make_account(client: TestClient) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte courant",
            "type": "CHECKING",
            "opening_balance": 0,
            "opening_date": "2026-01-01",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _make_category(client: TestClient) -> str:
    response = client.post("/api/v1/categories", json={"name": "Transport", "type": "EXPENSE"})
    assert response.status_code == 201
    return response.json()["id"]


def _make_expense(
    client: TestClient, account_id: str, category_id: str, *, payee_name: str, amount: int
) -> str:
    """Creates the payee inline via `payee_name` (get-or-create), the way the
    real app does — no explicit POST /payees."""
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-01",
            "amount": -amount,
            "type": "EXPENSE",
            "category_id": category_id,
            "payee_name": payee_name,
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _payee_id(client: TestClient, name: str) -> str:
    payees = client.get("/api/v1/payees").json()
    return next(p["id"] for p in payees if p["name"] == name)


def test_rename_payee(client: TestClient, session: Session) -> None:
    _make_user(session, email="alice@example.com", password="s3cret!")
    _login(client, email="alice@example.com", password="s3cret!")
    account_id = _make_account(client)
    category_id = _make_category(client)
    _make_expense(client, account_id, category_id, payee_name="CARTE SANEF 4 CB*", amount=240)

    payee_id = _payee_id(client, "CARTE SANEF 4 CB*")
    response = client.patch(f"/api/v1/payees/{payee_id}", json={"name": "Sanef"})

    assert response.status_code == 200
    assert response.json()["name"] == "Sanef"


def test_rename_onto_existing_name_is_conflict(client: TestClient, session: Session) -> None:
    _make_user(session, email="bob@example.com", password="s3cret!")
    _login(client, email="bob@example.com", password="s3cret!")
    account_id = _make_account(client)
    category_id = _make_category(client)
    _make_expense(client, account_id, category_id, payee_name="Sanef", amount=240)
    _make_expense(client, account_id, category_id, payee_name="CARTE SANEF AUTOROUTE CB*", amount=520)

    other_id = _payee_id(client, "CARTE SANEF AUTOROUTE CB*")
    response = client.patch(f"/api/v1/payees/{other_id}", json={"name": "Sanef"})

    assert response.status_code == 409


def test_merge_repoints_transactions_and_removes_sources(
    client: TestClient, session: Session
) -> None:
    _make_user(session, email="carol@example.com", password="s3cret!")
    _login(client, email="carol@example.com", password="s3cret!")
    account_id = _make_account(client)
    category_id = _make_category(client)
    _make_expense(client, account_id, category_id, payee_name="Sanef", amount=240)
    _make_expense(client, account_id, category_id, payee_name="CARTE SANEF 4 CB*", amount=240)
    _make_expense(client, account_id, category_id, payee_name="CARTE SANEF AUTOROUTE CB*", amount=520)

    target = _payee_id(client, "Sanef")
    sources = [
        _payee_id(client, "CARTE SANEF 4 CB*"),
        _payee_id(client, "CARTE SANEF AUTOROUTE CB*"),
    ]

    response = client.post(
        f"/api/v1/payees/{target}/merge", json={"source_payee_ids": sources}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["payee"]["name"] == "Sanef"
    assert body["transactions_repointed"] == 2
    assert set(body["merged_payee_ids"]) == set(sources)

    # The sources are gone and every transaction now points at the survivor —
    # the whole point of the merge, and the reason a bare DELETE isn't allowed.
    assert {p["id"] for p in client.get("/api/v1/payees").json()} == {target}
    transactions = client.get("/api/v1/transactions").json()["data"]
    assert {t["payee_id"] for t in transactions} == {target}


def test_merge_into_itself_is_rejected(client: TestClient, session: Session) -> None:
    _make_user(session, email="dave@example.com", password="s3cret!")
    _login(client, email="dave@example.com", password="s3cret!")
    account_id = _make_account(client)
    category_id = _make_category(client)
    _make_expense(client, account_id, category_id, payee_name="Sanef", amount=240)

    target = _payee_id(client, "Sanef")
    response = client.post(
        f"/api/v1/payees/{target}/merge", json={"source_payee_ids": [target]}
    )

    assert response.status_code == 422
    assert client.get("/api/v1/payees").json() != []


def test_merge_requires_at_least_one_source(client: TestClient, session: Session) -> None:
    _make_user(session, email="erin@example.com", password="s3cret!")
    _login(client, email="erin@example.com", password="s3cret!")
    account_id = _make_account(client)
    category_id = _make_category(client)
    _make_expense(client, account_id, category_id, payee_name="Sanef", amount=240)

    target = _payee_id(client, "Sanef")
    response = client.post(f"/api/v1/payees/{target}/merge", json={"source_payee_ids": []})

    assert response.status_code == 400


def test_cannot_merge_another_users_payee(client: TestClient, session: Session) -> None:
    _make_user(session, email="frank@example.com", password="s3cret!")
    _login(client, email="frank@example.com", password="s3cret!")
    frank_account = _make_account(client)
    frank_category = _make_category(client)
    _make_expense(client, frank_account, frank_category, payee_name="Chez Frank", amount=100)
    franks_payee = _payee_id(client, "Chez Frank")

    _make_user(session, email="grace@example.com", password="s3cret!")
    _login(client, email="grace@example.com", password="s3cret!")
    grace_account = _make_account(client)
    grace_category = _make_category(client)
    _make_expense(client, grace_account, grace_category, payee_name="Chez Grace", amount=100)
    graces_payee = _payee_id(client, "Chez Grace")

    response = client.post(
        f"/api/v1/payees/{graces_payee}/merge", json={"source_payee_ids": [franks_payee]}
    )

    assert response.status_code == 404

    # Frank's payee and his transaction survive untouched.
    _login(client, email="frank@example.com", password="s3cret!")
    assert {p["id"] for p in client.get("/api/v1/payees").json()} == {franks_payee}
