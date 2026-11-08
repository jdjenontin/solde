"""ACC-6 — balance adjustments on the system "Ajustement de solde" category.

"The ledger should have seen it" → an adjustment: one CLEARED transaction on
a per-user system category that is excluded from the budget, so its amount
flows through Ready-to-Assign and the conservation identity holds unchanged.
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


def _make_account(client: TestClient, *, opening_balance: int = 0, on_budget: bool = True) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte courant",
            "type": "CHECKING",
            "opening_balance": opening_balance,
            "opening_date": "2026-01-01",
            "on_budget": on_budget,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _adjust(client: TestClient, account_id: str, amount: int, *, date: str = "2026-03-31") -> dict:
    response = client.post(
        f"/api/v1/accounts/{account_id}/adjustments",
        json={"date": date, "amount": amount, "note": "relevé de mars"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _adjustment_category(client: TestClient) -> dict:
    categories = client.get("/api/v1/categories").json()
    system = [c for c in categories if c["system_kind"] == "ADJUSTMENT"]
    assert len(system) == 1
    return system[0]


def test_positive_and_negative_adjustments_share_one_system_category(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "alice@example.com")
    account = _make_account(client, opening_balance=100_000)

    assert not [c for c in client.get("/api/v1/categories").json() if c["system_kind"]]

    up = _adjust(client, account, 1_250)
    down = _adjust(client, account, -3_000, date="2026-04-30")

    category = _adjustment_category(client)
    assert category["name"] == "Ajustement de solde"
    assert category["exclude_from_budget"] is True
    assert category["parent_id"] is None
    assert up["type"] == "INCOME" and up["category_id"] == category["id"]
    assert down["type"] == "EXPENSE" and down["category_id"] == category["id"]
    assert up["status"] == "CLEARED"
    assert up["note"] == "relevé de mars"

    assert client.get(f"/api/v1/accounts/{account}").json()["balance"] == 100_000 + 1_250 - 3_000


def test_conservation_identity_holds_with_an_adjustment_on_an_on_budget_account(
    client: TestClient, session: Session
) -> None:
    """The adjustment moves the account balance; the category is excluded, so
    RTA absorbs exactly that amount — no envelope changes."""
    _login_fresh_user(client, session, "bob@example.com")
    account = _make_account(client, opening_balance=100_000)
    groceries = client.post(
        "/api/v1/categories", json={"name": "Courses", "type": "EXPENSE"}
    ).json()["id"]
    assert (
        client.put(
            f"/api/v1/budget/2026-03/categories/{groceries}", json={"assigned_amount": 40_000}
        ).status_code
        == 200
    )

    before = client.get("/api/v1/budget/2026-03").json()
    _adjust(client, account, -2_345, date="2026-03-15")
    after = client.get("/api/v1/budget/2026-03").json()

    balance = client.get(f"/api/v1/accounts/{account}").json()["balance"]
    assert balance == 100_000 - 2_345
    assert after["ready_to_assign"] == before["ready_to_assign"] - 2_345
    assert [c["available"] for c in after["categories"]] == [
        c["available"] for c in before["categories"]
    ]
    assert after["ready_to_assign"] + sum(c["available"] for c in after["categories"]) == balance
    # Not an envelope: the system category never appears in the budget.
    assert _adjustment_category(client)["id"] not in {c["category_id"] for c in after["categories"]}


def test_zero_adjustment_is_rejected(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "carol@example.com")
    account = _make_account(client)
    response = client.post(
        f"/api/v1/accounts/{account}/adjustments", json={"date": "2026-03-31", "amount": 0}
    )
    assert response.status_code == 422


def test_adjustment_on_another_users_account_is_404(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "dave@example.com")
    foreign = _make_account(client)
    client.post("/api/v1/auth/logout")
    _login_fresh_user(client, session, "eve@example.com")

    response = client.post(
        f"/api/v1/accounts/{foreign}/adjustments", json={"date": "2026-03-31", "amount": 100}
    )
    assert response.status_code == 404


def test_system_category_is_locked(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "frank@example.com")
    account = _make_account(client)
    _adjust(client, account, 500)
    category = _adjustment_category(client)
    group = client.post("/api/v1/categories", json={"name": "Divers", "type": "EXPENSE"}).json()

    archive = client.patch(f"/api/v1/categories/{category['id']}", json={"is_archived": True})
    assert archive.status_code == 422

    reparent = client.patch(f"/api/v1/categories/{category['id']}", json={"parent_id": group["id"]})
    assert reparent.status_code == 422

    unexclude = client.patch(
        f"/api/v1/categories/{category['id']}", json={"exclude_from_budget": False}
    )
    assert unexclude.status_code == 422
    assert unexclude.json()["error"]["details"]["field"] == "exclude_from_budget"

    # Cosmetic edits stay the user's.
    rename = client.patch(f"/api/v1/categories/{category['id']}", json={"name": "Ajustements"})
    assert rename.status_code == 200
    assert rename.json()["name"] == "Ajustements"
    assert rename.json()["system_kind"] == "ADJUSTMENT"


def test_a_user_cannot_hand_post_the_wrong_sign_elsewhere_but_can_on_the_system_category(
    client: TestClient, session: Session
) -> None:
    """The type-check exemption is scoped to the system category: an INCOME
    row on a user's EXPENSE category is still refused."""
    _login_fresh_user(client, session, "grace@example.com")
    account = _make_account(client)
    _adjust(client, account, -500)
    category = _adjustment_category(client)
    groceries = client.post(
        "/api/v1/categories", json={"name": "Courses", "type": "EXPENSE"}
    ).json()["id"]

    on_system = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account,
            "date": "2026-03-05",
            "amount": 900,
            "type": "INCOME",
            "category_id": category["id"],
        },
    )
    assert on_system.status_code == 201

    on_user = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account,
            "date": "2026-03-05",
            "amount": 900,
            "type": "INCOME",
            "category_id": groceries,
        },
    )
    assert on_user.status_code == 422


def test_export_includes_the_adjustment(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "heidi@example.com")
    account = _make_account(client)
    created = _adjust(client, account, -777)

    body = client.get("/api/v1/export", params={"format": "json"}).json()

    assert created["id"] in {t["id"] for t in body["transactions"]}
    assert _adjustment_category(client)["id"] in {c["id"] for c in body["categories"]}
