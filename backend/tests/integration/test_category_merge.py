"""Category merge ("Fusionner dans…") and drag-and-drop reorder."""

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User


def _login(client: TestClient, session: Session, email: str) -> None:
    session.add(User(email=email, password_hash=hash_password("s3cret!")))
    session.commit()
    client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"})


def _account(client: TestClient) -> str:
    return client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte",
            "type": "CHECKING",
            "opening_balance": 300_000,
            "opening_date": "2026-01-01",
        },
    ).json()["id"]


def _category(client: TestClient, name: str, **extra) -> str:
    body = {"name": name, "type": "EXPENSE", **extra}
    return client.post("/api/v1/categories", json=body).json()["id"]


def _spend(client: TestClient, account: str, category: str, day: str, amount: int) -> str:
    return client.post(
        "/api/v1/transactions",
        json={
            "account_id": account,
            "date": day,
            "amount": amount,
            "type": "EXPENSE",
            "category_id": category,
        },
    ).json()["id"]


def _assign(client: TestClient, month: str, category: str, amount: int) -> None:
    response = client.put(
        f"/api/v1/budget/{month}/categories/{category}", json={"assigned_amount": amount}
    )
    assert response.status_code == 200, response.text


def _conserves(client: TestClient, month: str, account: str) -> dict:
    budget = client.get(f"/api/v1/budget/{month}").json()
    balance = client.get(f"/api/v1/accounts/{account}").json()["balance"]
    assert budget["ready_to_assign"] + budget["total_available"] == balance
    return budget


def test_merge_moves_everything_and_conserves_money(client: TestClient, session: Session) -> None:
    _login(client, session, "merge@example.com")
    account = _account(client)
    courses, supermarche = _category(client, "Courses"), _category(client, "Supermarché")
    _assign(client, "2026-03", courses, 20_000)
    _assign(client, "2026-03", supermarche, 5_000)
    _assign(client, "2026-04", supermarche, 7_000)
    moved_txn = _spend(client, account, supermarche, "2026-03-10", -3_000)
    _spend(client, account, courses, "2026-03-11", -4_000)
    schedule = client.post(
        "/api/v1/schedules",
        json={
            "account_id": account,
            "category_id": supermarche,
            "amount": -1000,
            "type": "EXPENSE",
            "rrule": "RRULE:FREQ=MONTHLY",
            "dtstart": "2026-05-01",
        },
    ).json()
    rule = client.post(
        "/api/v1/rules",
        json={
            "name": "Lidl",
            "conditions": [{"field": "DESCRIPTION", "op": "CONTAINS", "value": "LIDL"}],
            "actions": {"set_category_id": supermarche},
        },
    ).json()
    before = _conserves(client, "2026-04", account)

    response = client.post(
        f"/api/v1/categories/{courses}/merge", json={"source_category_ids": [supermarche]}
    )
    assert response.status_code == 200, response.text
    assert response.json()["transactions_moved"] == 1
    assert response.json()["merged_category_ids"] == [supermarche]

    assert client.get(f"/api/v1/transactions/{moved_txn}").json()["category_id"] == courses
    assert client.get(f"/api/v1/schedules/{schedule['id']}").json()["category_id"] == courses
    rules = client.get("/api/v1/rules").json()
    assert {r["id"]: r["actions"]["set_category_id"] for r in rules}[rule["id"]] == courses
    assert supermarche not in {
        c["id"] for c in client.get("/api/v1/categories?include_archived=true").json()
    }

    march = {c["category_id"]: c for c in client.get("/api/v1/budget/2026-03").json()["categories"]}
    assert march[courses]["assigned"] == 25_000
    assert march[courses]["activity"] == -7_000
    after = _conserves(client, "2026-04", account)
    assert after["total_assigned"] == before["total_assigned"]


def test_merge_guards(client: TestClient, session: Session) -> None:
    _login(client, session, "merge-guards@example.com")
    courses = _category(client, "Courses")
    salary = client.post("/api/v1/categories", json={"name": "Salaire", "type": "INCOME"}).json()[
        "id"
    ]
    parent = _category(client, "Maison")
    _category(client, "Électricité", parent_id=parent)
    saved = _category(client, "Voyage")
    client.post("/api/v1/goals", json={"category_id": saved, "target_amount": 100_000})

    def merge(target: str, *sources: str) -> int:
        return client.post(
            f"/api/v1/categories/{target}/merge", json={"source_category_ids": list(sources)}
        ).status_code

    assert merge(courses, salary) == 422  # income into expense
    assert merge(courses, parent) == 422  # has children
    assert merge(courses, saved) == 422  # carries a goal
    assert merge(courses, courses) == 422  # nothing to merge
    assert merge(courses, "00000000-0000-0000-0000-000000000000") == 404


def test_reorder(client: TestClient, session: Session) -> None:
    _login(client, session, "reorder@example.com")
    a, b, c = _category(client, "A"), _category(client, "B"), _category(client, "C")
    response = client.post("/api/v1/categories/reorder", json={"ids": [c, a, b]})
    assert response.status_code == 200, response.text
    order = [x["id"] for x in response.json() if x["id"] in {a, b, c}]
    assert order == [c, a, b]
