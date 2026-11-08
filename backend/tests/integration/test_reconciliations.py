"""TXN-4b — guided statement reconciliation.

`reconciled_balance` sums only rows already RECONCILED, so a late row shows up
at the next close instead of corrupting a past one; a close is refused unless
it balances exactly; it never moves money; undo is latest-only.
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


def _make_account(client: TestClient, *, opening_balance: int = 100_000) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte courant",
            "type": "CHECKING",
            "opening_balance": opening_balance,
            "opening_date": "2026-01-01",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _category(client: TestClient) -> str:
    return client.post("/api/v1/categories", json={"name": "Courses", "type": "EXPENSE"}).json()[
        "id"
    ]


def _expense(
    client: TestClient, account: str, category: str, *, date: str, amount: int, status="CLEARED"
) -> str:
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account,
            "date": date,
            "amount": amount,
            "type": "EXPENSE",
            "category_id": category,
            "status": status,
            "description": f"expense {date}",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _preview(client: TestClient, account: str, *, date: str, balance: int) -> dict:
    response = client.get(
        f"/api/v1/accounts/{account}/reconcile",
        params={"statement_date": date, "statement_balance": balance},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _close(client: TestClient, account: str, *, date: str, balance: int, ids: list[str]):
    return client.post(
        f"/api/v1/accounts/{account}/reconciliations",
        json={"statement_date": date, "statement_balance": balance, "transaction_ids": ids},
    )


def _balances(client: TestClient, account: str) -> dict:
    body = client.get(f"/api/v1/accounts/{account}").json()
    return {k: body[k] for k in ("balance", "cleared_balance", "reconciled_balance")}


def test_preview_arithmetic_with_pre_existing_reconciled_rows_and_pending(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "alice@example.com")
    account = _make_account(client)
    category = _category(client)
    # A row reconciled by hand before v3.1 — no reconciliation_id, still counts.
    old = _expense(client, account, category, date="2026-01-10", amount=-10_000)
    assert (
        client.patch(
            f"/api/v1/transactions/{old}", json={"status": "RECONCILED"}
        ).status_code
        == 200
    )
    cleared = _expense(client, account, category, date="2026-02-03", amount=-2_500)
    pending = _expense(
        client, account, category, date="2026-02-20", amount=-4_000, status="PENDING"
    )
    _expense(client, account, category, date="2026-03-02", amount=-999)  # after the statement

    preview = _preview(client, account, date="2026-02-28", balance=87_500)

    assert preview["reconciled_balance"] == 100_000 - 10_000
    assert [c["id"] for c in preview["candidates"]] == [cleared, pending]
    assert [c["suggested"] for c in preview["candidates"]] == [True, False]
    assert preview["suggested_total"] == -2_500
    assert preview["difference"] == 87_500 - 90_000 - (-2_500) == 0
    assert preview["latest_statement_date"] is None


def test_close_locks_rows_and_never_moves_money(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "bob@example.com")
    account = _make_account(client)
    category = _category(client)
    a = _expense(client, account, category, date="2026-02-03", amount=-2_500)
    b = _expense(client, account, category, date="2026-02-10", amount=-1_500)
    before = _balances(client, account)

    response = _close(client, account, date="2026-02-28", balance=96_000, ids=[a, b])

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["transaction_count"] == 2
    assert body["statement_balance"] == 96_000
    after = _balances(client, account)
    assert after["balance"] == before["balance"]
    assert after["cleared_balance"] == before["cleared_balance"]
    assert after["reconciled_balance"] == 96_000
    rows = {t["id"]: t for t in client.get("/api/v1/transactions").json()["data"]}
    assert rows[a]["status"] == "RECONCILED" and rows[b]["status"] == "RECONCILED"
    history = client.get(f"/api/v1/accounts/{account}/reconciliations").json()
    assert [h["id"] for h in history] == [body["id"]]


def test_mismatch_is_refused_with_the_difference(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "carol@example.com")
    account = _make_account(client)
    category = _category(client)
    a = _expense(client, account, category, date="2026-02-03", amount=-2_500)

    response = _close(client, account, date="2026-02-28", balance=96_000, ids=[a])

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "RECONCILIATION_MISMATCH"
    assert response.json()["error"]["details"]["difference"] == 96_000 - 97_500
    assert client.get(f"/api/v1/accounts/{account}/reconciliations").json() == []
    assert _balances(client, account)["reconciled_balance"] == 100_000


def test_late_row_surfaces_at_the_next_close(client: TestClient, session: Session) -> None:
    """A BoursoBank row dated inside an already-closed period arrives later:
    the past close stays intact, the row is a candidate at the next one."""
    _login_fresh_user(client, session, "dave@example.com")
    account = _make_account(client)
    category = _category(client)
    a = _expense(client, account, category, date="2026-02-03", amount=-2_500)
    assert _close(client, account, date="2026-02-28", balance=97_500, ids=[a]).status_code == 201

    late = _expense(client, account, category, date="2026-02-15", amount=-700)
    march = _expense(client, account, category, date="2026-03-05", amount=-300)

    preview = _preview(client, account, date="2026-03-31", balance=96_500)
    assert preview["reconciled_balance"] == 97_500
    assert {c["id"] for c in preview["candidates"]} == {late, march}
    assert preview["difference"] == 0
    assert preview["latest_statement_date"] == "2026-02-28"
    assert (
        _close(client, account, date="2026-03-31", balance=96_500, ids=[late, march]).status_code
        == 201
    )


def test_statement_date_must_increase(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "erin@example.com")
    account = _make_account(client)
    assert _close(client, account, date="2026-02-28", balance=100_000, ids=[]).status_code == 201

    same = _close(client, account, date="2026-02-28", balance=100_000, ids=[])
    earlier = _close(client, account, date="2026-01-31", balance=100_000, ids=[])

    assert same.status_code == 422
    assert earlier.status_code == 422
    assert earlier.json()["error"]["details"]["latest_statement_date"] == "2026-02-28"


def test_ticked_rows_are_validated(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "frank@example.com")
    account = _make_account(client)
    other = _make_account(client)
    category = _category(client)
    foreign = _expense(client, other, category, date="2026-02-03", amount=-100)
    future = _expense(client, account, category, date="2026-03-03", amount=-100)
    done = _expense(client, account, category, date="2026-02-03", amount=-100)
    client.patch(f"/api/v1/transactions/{done}", json={"status": "RECONCILED"})

    assert (
        _close(client, account, date="2026-02-28", balance=99_900, ids=[foreign]).status_code == 422
    )
    assert (
        _close(client, account, date="2026-02-28", balance=99_800, ids=[future]).status_code == 422
    )
    assert _close(client, account, date="2026-02-28", balance=99_800, ids=[done]).status_code == 422
    assert (
        _close(
            client,
            account,
            date="2026-02-28",
            balance=99_900,
            ids=["00000000-0000-0000-0000-000000000000"],
        ).status_code
        == 404
    )


def test_undo_restores_cleared_and_only_the_latest_close(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "grace@example.com")
    account = _make_account(client)
    category = _category(client)
    a = _expense(client, account, category, date="2026-02-03", amount=-2_500)
    b = _expense(client, account, category, date="2026-03-03", amount=-1_000)
    first = _close(client, account, date="2026-02-28", balance=97_500, ids=[a]).json()["id"]
    second = _close(client, account, date="2026-03-31", balance=96_500, ids=[b]).json()["id"]
    before = _balances(client, account)

    not_latest = client.delete(f"/api/v1/accounts/{account}/reconciliations/{first}")
    assert not_latest.status_code == 409
    assert not_latest.json()["error"]["details"]["latest_reconciliation_id"] == second

    assert client.delete(f"/api/v1/accounts/{account}/reconciliations/{second}").status_code == 204
    rows = {t["id"]: t for t in client.get("/api/v1/transactions").json()["data"]}
    assert rows[b]["status"] == "CLEARED"
    assert rows[a]["status"] == "RECONCILED"
    after = _balances(client, account)
    assert after["balance"] == before["balance"]
    assert after["reconciled_balance"] == 97_500
    assert [h["id"] for h in client.get(f"/api/v1/accounts/{account}/reconciliations").json()] == [
        first
    ]
    # Now `first` is the latest and may be undone in turn.
    assert client.delete(f"/api/v1/accounts/{account}/reconciliations/{first}").status_code == 204
    assert _balances(client, account)["reconciled_balance"] == 100_000


def test_a_locked_row_cannot_be_unreconciled_by_hand(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "heidi@example.com")
    account = _make_account(client)
    category = _category(client)
    a = _expense(client, account, category, date="2026-02-03", amount=-2_500)
    _close(client, account, date="2026-02-28", balance=97_500, ids=[a])

    single = client.patch(f"/api/v1/transactions/{a}", json={"status": "CLEARED"})
    bulk = client.patch("/api/v1/transactions", json={"ids": [a], "status": "PENDING"})

    assert single.status_code == 422
    assert bulk.status_code == 422
    # Re-asserting RECONCILED is a no-op, not an error.
    assert (
        client.patch(f"/api/v1/transactions/{a}", json={"status": "RECONCILED"}).status_code
        == 200
    )


def test_reconciliation_is_scoped_to_the_user(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "ivan@example.com")
    account = _make_account(client)
    rid = _close(client, account, date="2026-02-28", balance=100_000, ids=[]).json()["id"]
    client.post("/api/v1/auth/logout")
    _login_fresh_user(client, session, "judy@example.com")

    assert (
        client.get(
            f"/api/v1/accounts/{account}/reconcile",
            params={"statement_date": "2026-03-31", "statement_balance": 0},
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/accounts/{account}/reconciliations").status_code == 404
    assert client.delete(f"/api/v1/accounts/{account}/reconciliations/{rid}").status_code == 404
