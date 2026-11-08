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


def _make_account(client: TestClient, *, name: str, opening_balance: int = 0) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": name,
            "type": "CHECKING",
            "opening_balance": opening_balance,
            "opening_date": "2026-01-01",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _balance(client: TestClient, account_id: str) -> int:
    return client.get(f"/api/v1/accounts/{account_id}").json()["balance"]


def test_transfer_moves_money_between_accounts(client: TestClient, session: Session) -> None:
    _make_user(session, email="alice@example.com", password="s3cret!")
    _login(client, email="alice@example.com", password="s3cret!")
    checking = _make_account(client, name="Compte courant", opening_balance=100000)
    savings = _make_account(client, name="Livret A", opening_balance=0)

    response = client.post(
        "/api/v1/transfers",
        json={
            "from_account_id": checking,
            "to_account_id": savings,
            "amount": 5000,
            "date": "2026-03-01",
            "note": "épargne",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["amount"] == 5000
    assert body["from_account_id"] == checking
    assert body["to_account_id"] == savings

    assert _balance(client, checking) == 95000
    assert _balance(client, savings) == 5000

    from_txn = client.get(f"/api/v1/transactions/{body['from_transaction_id']}").json()
    to_txn = client.get(f"/api/v1/transactions/{body['to_transaction_id']}").json()
    assert from_txn["amount"] == -5000
    assert to_txn["amount"] == 5000
    assert from_txn["transfer_group_id"] == to_txn["transfer_group_id"] == body["transfer_group_id"]
    assert from_txn["category_id"] is None
    assert to_txn["category_id"] is None


def test_transfer_requires_two_different_accounts(client: TestClient, session: Session) -> None:
    _make_user(session, email="bob@example.com", password="s3cret!")
    _login(client, email="bob@example.com", password="s3cret!")
    checking = _make_account(client, name="Compte courant")

    response = client.post(
        "/api/v1/transfers",
        json={
            "from_account_id": checking,
            "to_account_id": checking,
            "amount": 1000,
            "date": "2026-03-01",
        },
    )
    assert response.status_code == 422


def test_delete_transfer_removes_both_legs_and_restores_balances(
    client: TestClient, session: Session
) -> None:
    _make_user(session, email="carol@example.com", password="s3cret!")
    _login(client, email="carol@example.com", password="s3cret!")
    checking = _make_account(client, name="Compte courant", opening_balance=100000)
    savings = _make_account(client, name="Livret A", opening_balance=0)

    create_response = client.post(
        "/api/v1/transfers",
        json={
            "from_account_id": checking,
            "to_account_id": savings,
            "amount": 5000,
            "date": "2026-03-01",
        },
    )
    group_id = create_response.json()["transfer_group_id"]
    from_id = create_response.json()["from_transaction_id"]
    to_id = create_response.json()["to_transaction_id"]

    delete_response = client.delete(f"/api/v1/transfers/{group_id}")
    assert delete_response.status_code == 204

    assert _balance(client, checking) == 100000
    assert _balance(client, savings) == 0
    assert client.get(f"/api/v1/transactions/{from_id}").status_code == 404
    assert client.get(f"/api/v1/transactions/{to_id}").status_code == 404


def test_transfer_leg_cannot_be_deleted_individually(client: TestClient, session: Session) -> None:
    _make_user(session, email="dave@example.com", password="s3cret!")
    _login(client, email="dave@example.com", password="s3cret!")
    checking = _make_account(client, name="Compte courant", opening_balance=100000)
    savings = _make_account(client, name="Livret A", opening_balance=0)

    create_response = client.post(
        "/api/v1/transfers",
        json={
            "from_account_id": checking,
            "to_account_id": savings,
            "amount": 5000,
            "date": "2026-03-01",
        },
    )
    from_id = create_response.json()["from_transaction_id"]

    response = client.delete(f"/api/v1/transactions/{from_id}")
    assert response.status_code == 422


def test_transfers_are_scoped_per_user(client: TestClient, session: Session) -> None:
    _make_user(session, email="erin@example.com", password="s3cret!")
    _login(client, email="erin@example.com", password="s3cret!")
    checking = _make_account(client, name="Compte courant", opening_balance=100000)
    savings = _make_account(client, name="Livret A", opening_balance=0)
    create_response = client.post(
        "/api/v1/transfers",
        json={
            "from_account_id": checking,
            "to_account_id": savings,
            "amount": 5000,
            "date": "2026-03-01",
        },
    )
    group_id = create_response.json()["transfer_group_id"]

    _make_user(session, email="frank@example.com", password="s3cret!")
    _login(client, email="frank@example.com", password="s3cret!")
    assert client.get(f"/api/v1/transfers/{group_id}").status_code == 404


def _make_transfer(client: TestClient, from_id: str, to_id: str, amount: int = 5000) -> dict:
    response = client.post(
        "/api/v1/transfers",
        json={
            "from_account_id": from_id,
            "to_account_id": to_id,
            "amount": amount,
            "date": "2026-03-01",
        },
    )
    assert response.status_code == 201
    return response.json()


def test_update_transfer_moves_both_legs_together(client: TestClient, session: Session) -> None:
    _make_user(session, email="gina@example.com", password="s3cret!")
    _login(client, email="gina@example.com", password="s3cret!")
    checking = _make_account(client, name="Compte courant", opening_balance=100000)
    savings = _make_account(client, name="Livret A")
    pel = _make_account(client, name="PEL")
    created = _make_transfer(client, checking, savings)
    client.patch(f"/api/v1/transactions/{created['to_transaction_id']}", json={"status": "CLEARED"})

    response = client.patch(
        f"/api/v1/transfers/{created['transfer_group_id']}",
        json={"to_account_id": pel, "amount": 7500, "date": "2026-03-05", "note": "PEL"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["transfer_group_id"] == created["transfer_group_id"]
    assert body["from_transaction_id"] == created["from_transaction_id"]
    assert (body["to_account_id"], body["amount"], body["date"]) == (pel, 7500, "2026-03-05")
    assert body["locked"] is False

    assert _balance(client, checking) == 92500
    assert _balance(client, savings) == 0
    assert _balance(client, pel) == 7500
    from_txn = client.get(f"/api/v1/transactions/{body['from_transaction_id']}").json()
    to_txn = client.get(f"/api/v1/transactions/{body['to_transaction_id']}").json()
    assert (from_txn["amount"], from_txn["date"], from_txn["note"]) == (-7500, "2026-03-05", "PEL")
    assert (to_txn["amount"], to_txn["date"], to_txn["note"]) == (7500, "2026-03-05", "PEL")
    assert to_txn["status"] == "CLEARED"  # a leg's status survives the edit


def test_update_transfer_keeps_two_different_accounts(client: TestClient, session: Session) -> None:
    _make_user(session, email="hugo@example.com", password="s3cret!")
    _login(client, email="hugo@example.com", password="s3cret!")
    checking = _make_account(client, name="Compte courant", opening_balance=100000)
    savings = _make_account(client, name="Livret A")
    created = _make_transfer(client, checking, savings)

    response = client.patch(
        f"/api/v1/transfers/{created['transfer_group_id']}", json={"to_account_id": checking}
    )
    assert response.status_code == 422
    assert _balance(client, savings) == 5000


def test_reconciled_transfer_cannot_be_edited(client: TestClient, session: Session) -> None:
    _make_user(session, email="ines@example.com", password="s3cret!")
    _login(client, email="ines@example.com", password="s3cret!")
    checking = _make_account(client, name="Compte courant", opening_balance=100000)
    savings = _make_account(client, name="Livret A")
    created = _make_transfer(client, checking, savings)
    client.patch(
        f"/api/v1/transactions/{created['from_transaction_id']}", json={"status": "RECONCILED"}
    )

    group = created["transfer_group_id"]
    assert client.get(f"/api/v1/transfers/{group}").json()["locked"] is True
    assert client.patch(f"/api/v1/transfers/{group}", json={"amount": 1}).status_code == 422
    assert _balance(client, checking) == 95000


def test_update_transfer_is_scoped_per_user(client: TestClient, session: Session) -> None:
    _make_user(session, email="jade@example.com", password="s3cret!")
    _login(client, email="jade@example.com", password="s3cret!")
    checking = _make_account(client, name="Compte courant", opening_balance=100000)
    savings = _make_account(client, name="Livret A")
    group = _make_transfer(client, checking, savings)["transfer_group_id"]

    _make_user(session, email="karl@example.com", password="s3cret!")
    _login(client, email="karl@example.com", password="s3cret!")
    other = _make_account(client, name="Autre")
    assert client.patch(f"/api/v1/transfers/{group}", json={"amount": 1}).status_code == 404

    # nor can the owner point a leg at someone else's account
    _login(client, email="jade@example.com", password="s3cret!")
    response = client.patch(f"/api/v1/transfers/{group}", json={"to_account_id": other})
    assert response.status_code == 404
