"""The register's bulk bar and running balance (redesign API gaps)."""

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User


def _login(client: TestClient, session: Session, email: str) -> None:
    session.add(User(email=email, password_hash=hash_password("s3cret!")))
    session.commit()
    client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"})


def _account(client: TestClient, *, opening: int = 100_000, on_budget: bool = True) -> str:
    return client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte",
            "type": "CHECKING" if on_budget else "INVESTMENT",
            "opening_balance": opening,
            "opening_date": "2026-01-01",
            "on_budget": on_budget,
        },
    ).json()["id"]


def _category(client: TestClient, name: str, type_: str = "EXPENSE") -> str:
    return client.post("/api/v1/categories", json={"name": name, "type": type_}).json()["id"]


def _expense(client: TestClient, account: str, category: str, day: str, amount: int) -> str:
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account,
            "date": day,
            "amount": amount,
            "type": "EXPENSE",
            "category_id": category,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _get(client: TestClient, txn: str) -> dict:
    return client.get(f"/api/v1/transactions/{txn}").json()


def test_bulk_recategorise_and_tag(client: TestClient, session: Session) -> None:
    _login(client, session, "bulk@example.com")
    account, courses, resto = (
        _account(client),
        _category(client, "Courses"),
        _category(client, "Resto"),
    )
    tag = client.post("/api/v1/tags", json={"name": "Vacances"}).json()["id"]
    a = _expense(client, account, courses, "2026-03-01", -1000)
    b = _expense(client, account, courses, "2026-03-02", -2000)

    response = client.patch(
        "/api/v1/transactions", json={"ids": [a, b], "category_id": resto, "add_tag_ids": [tag]}
    )
    assert response.status_code == 200, response.text
    assert {(r["category_id"], tuple(r["tag_ids"])) for r in response.json()} == {(resto, (tag,))}

    client.patch("/api/v1/transactions", json={"ids": [a], "remove_tag_ids": [tag]})
    assert _get(client, a)["tag_ids"] == [] and _get(client, b)["tag_ids"] == [tag]


def test_bulk_edit_is_all_or_nothing_and_keeps_the_single_row_rules(
    client: TestClient, session: Session
) -> None:
    _login(client, session, "bulk-rules@example.com")
    account, courses = _account(client), _category(client, "Courses")
    salary = _category(client, "Salaire", "INCOME")
    ok = _expense(client, account, courses, "2026-03-01", -1000)
    locked = _expense(client, account, courses, "2026-03-02", -2000)
    client.patch(f"/api/v1/transactions/{locked}", json={"status": "RECONCILED"})
    other = _category(client, "Autre")

    refused = client.patch("/api/v1/transactions", json={"ids": [ok, locked], "category_id": other})
    assert refused.status_code == 422
    assert _get(client, ok)["category_id"] == courses  # nothing committed

    # An income category can't be put on an expense, in bulk either.
    wrong_type = client.patch("/api/v1/transactions", json={"ids": [ok], "category_id": salary})
    assert wrong_type.status_code == 422
    assert client.patch("/api/v1/transactions", json={"ids": [ok]}).status_code == 400


def test_bulk_delete(client: TestClient, session: Session) -> None:
    _login(client, session, "bulk-delete@example.com")
    account, courses = _account(client), _category(client, "Courses")
    a = _expense(client, account, courses, "2026-03-01", -1000)
    b = _expense(client, account, courses, "2026-03-02", -2000)
    locked = _expense(client, account, courses, "2026-03-03", -3000)
    client.patch(f"/api/v1/transactions/{locked}", json={"status": "RECONCILED"})

    assert (
        client.post("/api/v1/transactions/bulk-delete", json={"ids": [a, locked]}).status_code
        == 422
    )
    assert client.get(f"/api/v1/transactions/{a}").status_code == 200
    assert client.post("/api/v1/transactions/bulk-delete", json={"ids": [a, b]}).status_code == 204
    assert client.get(f"/api/v1/transactions/{a}").status_code == 404
    assert client.get(f"/api/v1/transactions/{b}").status_code == 404


def test_running_balance_on_an_account_register(client: TestClient, session: Session) -> None:
    _login(client, session, "running@example.com")
    account, courses = _account(client, opening=100_000), _category(client, "Courses")
    _expense(client, account, courses, "2026-03-01", -1000)
    _expense(client, account, courses, "2026-03-01", -2000)
    _expense(client, account, courses, "2026-03-05", -500)

    page = client.get("/api/v1/transactions", params={"account_id": account}).json()["data"]
    # Newest first; each row shows the balance just after it. The two rows on
    # the 1st are ordered by id, the register's own tie-break.
    balances = [r["running_balance"] for r in page]
    assert balances[0] == 96_500
    assert sorted(balances[1:]) == [97_000, 98_000] or sorted(balances[1:]) == [97_000, 99_000]
    newest, *_ = page
    account_balance = client.get(f"/api/v1/accounts/{account}").json()["balance"]
    assert newest["running_balance"] == account_balance
    # Paging keeps the figures consistent with the whole ledger.
    first = client.get("/api/v1/transactions", params={"account_id": account, "limit": 1}).json()
    second = client.get(
        "/api/v1/transactions",
        params={"account_id": account, "limit": 1, "cursor": first["next_cursor"]},
    ).json()
    assert first["data"][0]["running_balance"] == 96_500
    assert second["data"][0]["running_balance"] == 97_000
    # Not filtered to one account: no running balance.
    assert client.get("/api/v1/transactions").json()["data"][0]["running_balance"] is None


def test_running_balance_follows_the_valuation_rule(client: TestClient, session: Session) -> None:
    _login(client, session, "running-valued@example.com")
    pea = _account(client, opening=0, on_budget=False)
    for day, amount in (("2026-02-10", 10_000), ("2026-04-10", 2_000)):
        client.post(
            "/api/v1/transactions",
            json={"account_id": pea, "date": day, "amount": amount, "type": "INCOME"},
        )
    client.post(f"/api/v1/accounts/{pea}/valuations", json={"date": "2026-03-31", "value": 150_000})

    page = client.get("/api/v1/transactions", params={"account_id": pea}).json()["data"]
    by_date = {r["date"]: r["running_balance"] for r in page}
    assert by_date == {"2026-04-10": 152_000, "2026-02-10": 10_000}
