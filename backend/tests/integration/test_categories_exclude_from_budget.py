"""CAT-7 — a category excluded from the envelope budget.

Its spending still moves account balances, so under the conservation identity
(`ready_to_assign + Σ available = Σ on-budget balances`) it flows through
Ready-to-Assign, exactly like income does.
"""

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User


def _login_fresh_user(client: TestClient, session: Session, email: str) -> None:
    user = User(email=email, password_hash=hash_password("s3cret!"))
    session.add(user)
    session.commit()
    assert (
        client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"}).status_code
        == 200
    )


def _make_account(client: TestClient, *, opening_balance: int = 0) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte courant",
            "type": "CHECKING",
            "opening_balance": opening_balance,
            "opening_date": "2026-01-01",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _make_category(
    client: TestClient,
    *,
    name: str,
    type_: str = "EXPENSE",
    parent_id: str | None = None,
    exclude: bool = False,
) -> str:
    response = client.post(
        "/api/v1/categories",
        json={
            "name": name,
            "type": type_,
            "parent_id": parent_id,
            "exclude_from_budget": exclude,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _expense(client: TestClient, *, account_id: str, category_id: str, amount: int) -> None:
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-05",
            "amount": amount,
            "type": "EXPENSE",
            "category_id": category_id,
        },
    )
    assert response.status_code == 201, response.text


def _budget(client: TestClient, month: str = "2026-03") -> dict:
    response = client.get(f"/api/v1/budget/{month}")
    assert response.status_code == 200
    return response.json()


def test_excluded_category_is_absent_from_the_budget(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "alice@example.com")
    account = _make_account(client, opening_balance=100000)
    groceries = _make_category(client, name="Courses")
    reimbursed = _make_category(client, name="Frais pro remboursés", exclude=True)

    _expense(client, account_id=account, category_id=reimbursed, amount=-20000)

    budget = _budget(client)
    rows = {c["category_id"] for c in budget["categories"]}
    assert groceries in rows
    assert reimbursed not in rows
    assert budget["total_activity"] == 0


def test_excluded_spending_flows_through_ready_to_assign(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "bob@example.com")
    account = _make_account(client, opening_balance=100000)
    reimbursed = _make_category(client, name="Frais pro remboursés", exclude=True)

    before = _budget(client)["ready_to_assign"]
    _expense(client, account_id=account, category_id=reimbursed, amount=-20000)
    after = _budget(client)["ready_to_assign"]

    # No envelope absorbed it, so Ready-to-Assign did — the whole point of CAT-7.
    assert after == before - 20000


def test_conservation_identity_holds_with_an_excluded_expense(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "carol@example.com")
    account = _make_account(client, opening_balance=100000)
    groceries = _make_category(client, name="Courses")
    reimbursed = _make_category(client, name="Frais pro remboursés", exclude=True)

    assert (
        client.put(
            f"/api/v1/budget/2026-03/categories/{groceries}", json={"assigned_amount": 40000}
        ).status_code
        == 200
    )
    _expense(client, account_id=account, category_id=groceries, amount=-15000)
    _expense(client, account_id=account, category_id=reimbursed, amount=-20000)

    budget = _budget(client)
    balance = client.get(f"/api/v1/accounts/{account}").json()["balance"]
    total_available = sum(c["available"] for c in budget["categories"])

    assert balance == 100000 - 15000 - 20000
    assert budget["ready_to_assign"] + total_available == balance


def test_excluded_category_cannot_be_assigned_to(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "dave@example.com")
    reimbursed = _make_category(client, name="Frais pro remboursés", exclude=True)

    response = client.put(
        f"/api/v1/budget/2026-03/categories/{reimbursed}", json={"assigned_amount": 1000}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNPROCESSABLE"


def test_excluding_a_group_with_children_is_rejected(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "erin@example.com")
    group = _make_category(client, name="Divers")
    _make_category(client, name="Autres", parent_id=group)

    response = client.patch(
        f"/api/v1/categories/{group}", json={"exclude_from_budget": True}
    )
    assert response.status_code == 422


def test_a_child_cannot_be_added_under_an_excluded_category(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "frank@example.com")
    excluded = _make_category(client, name="Frais pro remboursés", exclude=True)

    response = client.post(
        "/api/v1/categories",
        json={"name": "Repas", "type": "EXPENSE", "parent_id": excluded},
    )
    assert response.status_code == 422


def test_a_category_with_a_goal_cannot_be_excluded(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "grace@example.com")
    goal = client.post("/api/v1/goals", json={"name": "Vacances", "target_amount": 200000})
    assert goal.status_code == 201, goal.text
    category_id = goal.json()["category_id"]

    response = client.patch(
        f"/api/v1/categories/{category_id}", json={"exclude_from_budget": True}
    )
    assert response.status_code == 422


def test_unexcluding_restores_the_envelope(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "heidi@example.com")
    account = _make_account(client, opening_balance=100000)
    category = _make_category(client, name="Frais pro remboursés", exclude=True)
    _expense(client, account_id=account, category_id=category, amount=-20000)

    assert (
        client.patch(
            f"/api/v1/categories/{category}", json={"exclude_from_budget": False}
        ).status_code
        == 200
    )

    budget = _budget(client)
    row = next(c for c in budget["categories"] if c["category_id"] == category)
    assert row["activity"] == -20000
    assert budget["ready_to_assign"] + sum(c["available"] for c in budget["categories"]) == 80000
