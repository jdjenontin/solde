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


def _make_account(
    client: TestClient, *, name: str = "Compte courant", opening_balance: int = 0
) -> str:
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


def _make_category(client: TestClient, *, name: str, type_: str) -> str:
    response = client.post("/api/v1/categories", json={"name": name, "type": type_})
    assert response.status_code == 201
    return response.json()["id"]


def _balance(client: TestClient, account_id: str) -> int:
    response = client.get(f"/api/v1/accounts/{account_id}")
    assert response.status_code == 200
    return response.json()["balance"]


def test_record_income_raises_balance(client: TestClient, session: Session) -> None:
    _make_user(session, email="alice@example.com", password="s3cret!")
    _login(client, email="alice@example.com", password="s3cret!")
    account_id = _make_account(client, opening_balance=0)
    salary = _make_category(client, name="Salaire", type_="INCOME")

    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-01",
            "amount": 300000,
            "type": "INCOME",
            "category_id": salary,
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["amount"] == 300000
    assert body["is_split"] is False
    assert _balance(client, account_id) == 300000


def test_expense_without_category_or_splits_is_rejected(
    client: TestClient, session: Session
) -> None:
    _make_user(session, email="bob@example.com", password="s3cret!")
    _login(client, email="bob@example.com", password="s3cret!")
    account_id = _make_account(client)

    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-01",
            "amount": -1000,
            "type": "EXPENSE",
        },
    )
    assert response.status_code == 422


def test_income_amount_must_be_positive(client: TestClient, session: Session) -> None:
    _make_user(session, email="ivan@example.com", password="s3cret!")
    _login(client, email="ivan@example.com", password="s3cret!")
    account_id = _make_account(client)
    salary = _make_category(client, name="Salaire", type_="INCOME")

    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-01",
            "amount": -300000,
            "type": "INCOME",
            "category_id": salary,
        },
    )
    assert response.status_code == 422


def test_split_expense_sums_to_amount_and_is_rejected_on_mismatch(
    client: TestClient, session: Session
) -> None:
    _make_user(session, email="carol@example.com", password="s3cret!")
    _login(client, email="carol@example.com", password="s3cret!")
    account_id = _make_account(client, opening_balance=100000)
    groceries = _make_category(client, name="Courses", type_="EXPENSE")
    household = _make_category(client, name="Maison", type_="EXPENSE")
    alcohol = _make_category(client, name="Alcool", type_="EXPENSE")

    mismatched = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-12",
            "amount": -5678,
            "type": "EXPENSE",
            "splits": [
                {"category_id": groceries, "amount": -4000},
                {"category_id": household, "amount": -1000},
            ],
        },
    )
    assert mismatched.status_code == 422
    assert mismatched.json()["error"]["code"] == "SPLIT_SUM_MISMATCH"

    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-12",
            "amount": -5678,
            "type": "EXPENSE",
            "payee_name": "E.Leclerc",
            "splits": [
                {"category_id": groceries, "amount": -4000},
                {"category_id": household, "amount": -1000},
                {"category_id": alcohol, "amount": -678},
            ],
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["is_split"] is True
    assert body["category_id"] is None
    assert {s["category_id"] for s in body["splits"]} == {groceries, household, alcohol}
    assert _balance(client, account_id) == 100000 - 5678


def test_payee_name_get_or_create_reuses_same_payee(client: TestClient, session: Session) -> None:
    _make_user(session, email="dave@example.com", password="s3cret!")
    _login(client, email="dave@example.com", password="s3cret!")
    account_id = _make_account(client)
    groceries = _make_category(client, name="Courses", type_="EXPENSE")

    first = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-01",
            "amount": -1000,
            "type": "EXPENSE",
            "category_id": groceries,
            "payee_name": "E.Leclerc",
        },
    )
    second = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-04-01",
            "amount": -2000,
            "type": "EXPENSE",
            "category_id": groceries,
            "payee_name": "E.Leclerc",
        },
    )
    assert first.json()["payee_id"] == second.json()["payee_id"]
    assert len(client.get("/api/v1/payees").json()) == 1


def test_tags_attach_to_transaction(client: TestClient, session: Session) -> None:
    _make_user(session, email="erin@example.com", password="s3cret!")
    _login(client, email="erin@example.com", password="s3cret!")
    account_id = _make_account(client)
    groceries = _make_category(client, name="Courses", type_="EXPENSE")
    tag_response = client.post("/api/v1/tags", json={"name": "remboursable"})
    tag_id = tag_response.json()["id"]

    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-01",
            "amount": -1000,
            "type": "EXPENSE",
            "category_id": groceries,
            "tag_ids": [tag_id],
        },
    )
    assert response.status_code == 201
    assert response.json()["tag_ids"] == [tag_id]


def test_update_transaction_edits_fields(client: TestClient, session: Session) -> None:
    _make_user(session, email="frank@example.com", password="s3cret!")
    _login(client, email="frank@example.com", password="s3cret!")
    account_id = _make_account(client, opening_balance=50000)
    groceries = _make_category(client, name="Courses", type_="EXPENSE")

    create_response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-01",
            "amount": -1000,
            "type": "EXPENSE",
            "category_id": groceries,
        },
    )
    transaction_id = create_response.json()["id"]

    update_response = client.patch(
        f"/api/v1/transactions/{transaction_id}", json={"amount": -2000, "note": "correction"}
    )
    assert update_response.status_code == 200
    assert update_response.json()["amount"] == -2000
    assert update_response.json()["note"] == "correction"
    assert _balance(client, account_id) == 50000 - 2000


def test_delete_transaction_reverts_balance(client: TestClient, session: Session) -> None:
    _make_user(session, email="gina@example.com", password="s3cret!")
    _login(client, email="gina@example.com", password="s3cret!")
    account_id = _make_account(client, opening_balance=10000)
    groceries = _make_category(client, name="Courses", type_="EXPENSE")

    create_response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-01",
            "amount": -1000,
            "type": "EXPENSE",
            "category_id": groceries,
        },
    )
    transaction_id = create_response.json()["id"]
    assert _balance(client, account_id) == 9000

    delete_response = client.delete(f"/api/v1/transactions/{transaction_id}")
    assert delete_response.status_code == 204
    assert _balance(client, account_id) == 10000
    assert client.get(f"/api/v1/transactions/{transaction_id}").status_code == 404


def test_reconciled_transaction_is_protected_from_edits(
    client: TestClient, session: Session
) -> None:
    _make_user(session, email="heidi@example.com", password="s3cret!")
    _login(client, email="heidi@example.com", password="s3cret!")
    account_id = _make_account(client)
    groceries = _make_category(client, name="Courses", type_="EXPENSE")

    create_response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-01",
            "amount": -1000,
            "type": "EXPENSE",
            "category_id": groceries,
        },
    )
    transaction_id = create_response.json()["id"]

    status_response = client.patch(
        f"/api/v1/transactions/{transaction_id}", json={"status": "RECONCILED"}
    )
    assert status_response.status_code == 200
    assert status_response.json()["status"] == "RECONCILED"

    edit_response = client.patch(f"/api/v1/transactions/{transaction_id}", json={"note": "oops"})
    assert edit_response.status_code == 422

    # Un-reconciling in the same body doesn't unlock the edit: edits are
    # checked against the row as stored, and the whole PATCH is refused.
    sneaky = client.patch(
        f"/api/v1/transactions/{transaction_id}", json={"status": "CLEARED", "amount": -1}
    )
    assert sneaky.status_code == 422
    row = client.get(f"/api/v1/transactions/{transaction_id}").json()
    assert (row["status"], row["amount"]) == ("RECONCILED", -1000)

    delete_response = client.delete(f"/api/v1/transactions/{transaction_id}")
    assert delete_response.status_code == 422

    # A status-only PATCH is still allowed on a hand-reconciled row.
    unreconcile = client.patch(f"/api/v1/transactions/{transaction_id}", json={"status": "CLEARED"})
    assert unreconcile.status_code == 200
    assert unreconcile.json()["status"] == "CLEARED"


def test_category_filter_finds_split_transactions(client: TestClient, session: Session) -> None:
    """A split row has no `category_id` of its own — its lines carry the
    categories — so the filter has to look at them, or the register shows less
    than the envelope's activity counts."""
    _make_user(session, email="sally@example.com", password="s3cret!")
    _login(client, email="sally@example.com", password="s3cret!")
    account_id = _make_account(client)
    outings = _make_category(client, name="Sorties", type_="EXPENSE")
    trips = _make_category(client, name="Voyages", type_="EXPENSE")
    unused = _make_category(client, name="Pharmacie", type_="EXPENSE")

    direct = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-01",
            "amount": -3290,
            "type": "EXPENSE",
            "category_id": outings,
        },
    ).json()["id"]
    split = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-02",
            "amount": -13200,
            "type": "EXPENSE",
            "splits": [
                {"category_id": outings, "amount": -5000},
                {"category_id": outings, "amount": -3000},
                {"category_id": trips, "amount": -5200},
            ],
        },
    ).json()["id"]

    def listed(category_id: str) -> list[str]:
        response = client.get("/api/v1/transactions", params={"category_id": category_id})
        assert response.status_code == 200
        return [row["id"] for row in response.json()["data"]]

    # Two lines in one category still list the transaction once.
    assert listed(outings) == [split, direct]
    assert listed(trips) == [split]
    assert listed(unused) == []


def test_list_transactions_filters_by_account_and_status(
    client: TestClient, session: Session
) -> None:
    _make_user(session, email="judy@example.com", password="s3cret!")
    _login(client, email="judy@example.com", password="s3cret!")
    account_a = _make_account(client, name="Compte A")
    account_b = _make_account(client, name="Compte B")
    groceries = _make_category(client, name="Courses", type_="EXPENSE")

    client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_a,
            "date": "2026-03-01",
            "amount": -1000,
            "type": "EXPENSE",
            "category_id": groceries,
            "status": "PENDING",
        },
    )
    client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_b,
            "date": "2026-03-02",
            "amount": -2000,
            "type": "EXPENSE",
            "category_id": groceries,
        },
    )

    by_account = client.get("/api/v1/transactions", params={"account_id": account_a})
    assert by_account.status_code == 200
    assert len(by_account.json()["data"]) == 1
    assert by_account.json()["data"][0]["amount"] == -1000

    by_status = client.get("/api/v1/transactions", params={"status": "PENDING"})
    assert len(by_status.json()["data"]) == 1


def test_transactions_are_scoped_per_user(client: TestClient, session: Session) -> None:
    _make_user(session, email="kevin@example.com", password="s3cret!")
    _login(client, email="kevin@example.com", password="s3cret!")
    account_id = _make_account(client)
    groceries = _make_category(client, name="Courses", type_="EXPENSE")
    create_response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-01",
            "amount": -1000,
            "type": "EXPENSE",
            "category_id": groceries,
        },
    )
    transaction_id = create_response.json()["id"]

    _make_user(session, email="laura@example.com", password="s3cret!")
    _login(client, email="laura@example.com", password="s3cret!")
    assert client.get(f"/api/v1/transactions/{transaction_id}").status_code == 404
