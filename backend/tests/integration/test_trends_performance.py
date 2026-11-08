"""DASH-6 `/reports/trends` and DASH-7 `/reports/budget-performance`."""

from datetime import date

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User
from app.services import budgets as budgets_service


def _login_fresh_user(client: TestClient, session: Session, email: str) -> None:
    user = User(email=email, password_hash=hash_password("s3cret!"))
    session.add(user)
    session.commit()
    assert (
        client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"}).status_code
        == 200
    )


def _account(client: TestClient) -> str:
    return client.post(
        "/api/v1/accounts",
        json={
            "name": "Courant",
            "type": "CHECKING",
            "opening_balance": 500_000,
            "opening_date": "2024-01-01",
        },
    ).json()["id"]


def _category(
    client: TestClient, name: str, *, exclude: bool = False, parent: str | None = None
) -> str:
    response = client.post(
        "/api/v1/categories",
        json={"name": name, "type": "EXPENSE", "exclude_from_budget": exclude, "parent_id": parent},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _expense(client, account, category, *, date: str, amount: int, payee: str | None = None):
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account,
            "date": date,
            "amount": amount,
            "type": "EXPENSE",
            "category_id": category,
            "payee_name": payee,
        },
    )
    assert response.status_code == 201, response.text


def _shift(month: date, delta: int) -> str:
    index = month.year * 12 + month.month - 1 + delta
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def test_trends_by_category_with_missing_months_and_flags(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "alice@example.com")
    account = _account(client)
    groceries = _category(client, "Courses")
    refunds = _category(client, "Remboursements", exclude=True)
    _expense(client, account, groceries, date="2026-01-15", amount=-10_000)
    # February has nothing — a missing month reads as zero, not as absent.
    _expense(client, account, groceries, date="2026-03-15", amount=-15_000)
    _expense(client, account, groceries, date="2026-04-15", amount=-12_000)
    _expense(client, account, refunds, date="2026-04-02", amount=-500)
    _expense(client, account, groceries, date="2025-04-10", amount=-8_000)  # a year before

    body = client.get(
        "/api/v1/reports/trends",
        params={"group_by": "category", "from": "2026-01", "to": "2026-04"},
    ).json()

    assert body["periods"] == ["2026-01", "2026-02", "2026-03", "2026-04"]
    by_name = {g["name"]: g for g in body["groups"]}
    assert by_name["Courses"]["series"] == [-10_000, 0, -15_000, -12_000]
    assert by_name["Courses"]["total"] == -37_000
    assert by_name["Courses"]["mom_pct"] == -20  # 12 000 vs 15 000
    assert by_name["Courses"]["yoy_pct"] == 50  # 12 000 vs 8 000
    assert by_name["Courses"]["exclude_from_budget"] is False
    assert by_name["Remboursements"]["exclude_from_budget"] is True
    assert by_name["Remboursements"]["mom_pct"] is None  # nothing in March
    # Sorted by magnitude: the big one first.
    assert [g["name"] for g in body["groups"]] == ["Courses", "Remboursements"]


def test_trends_by_payee(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "bob@example.com")
    account = _account(client)
    groceries = _category(client, "Courses")
    _expense(client, account, groceries, date="2026-02-10", amount=-3_000, payee="Leclerc")
    _expense(client, account, groceries, date="2026-03-10", amount=-6_000, payee="Leclerc")
    _expense(client, account, groceries, date="2026-03-12", amount=-1_000, payee="Lidl")
    _expense(client, account, groceries, date="2026-03-20", amount=-2_000)  # no payee: not a group

    body = client.get(
        "/api/v1/reports/trends", params={"group_by": "payee", "from": "2026-02", "to": "2026-03"}
    ).json()

    by_name = {g["name"]: g for g in body["groups"]}
    assert by_name["Leclerc"]["series"] == [-3_000, -6_000]
    assert by_name["Leclerc"]["mom_pct"] == 100
    assert by_name["Lidl"]["series"] == [0, -1_000]
    assert set(by_name) == {"Leclerc", "Lidl"}


def test_budget_performance_counts_each_month_once(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "carol@example.com")
    account = _account(client)
    groceries = _category(client, "Courses")
    untouched = _category(client, "Vacances")
    this_month = budgets_service.current_month()
    m1, m2, m3 = (_shift(this_month, -3), _shift(this_month, -2), _shift(this_month, -1))

    for month, assigned, spent in (
        (m1, 20_000, -25_000),
        (m2, 20_000, -15_000),
        (m3, 20_000, -21_000),
    ):
        assert (
            client.put(
                f"/api/v1/budget/{month}/categories/{groceries}", json={"assigned_amount": assigned}
            ).status_code
            == 200
        )
        _expense(client, account, groceries, date=f"{month}-10", amount=spent)
    # This month is in progress and must not count.
    _expense(client, account, groceries, date=f"{this_month.strftime('%Y-%m')}-01", amount=-99_999)

    body = client.get("/api/v1/reports/budget-performance", params={"months": 6}).json()

    assert body["months"] == 6
    assert body["to_period"] == m3
    rows = {r["name"]: r for r in body["rows"]}
    assert "Vacances" not in rows  # never touched: no verdict
    courses = rows["Courses"]
    assert courses["months_over"] == 2
    assert courses["months_under"] == 1
    assert courses["months_over"] + courses["months_under"] == 3
    assert courses["avg_overspend"] == -3_000  # (−5 000 + −1 000) / 2
    assert courses["avg_left"] == 5_000
    assert courses["assigned_total"] == 60_000
    assert courses["activity_total"] == -61_000
    assert untouched not in {r["category_id"] for r in body["rows"]}


def test_reports_are_scoped_to_the_user(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "dave@example.com")
    account = _account(client)
    groceries = _category(client, "Courses")
    _expense(client, account, groceries, date="2026-03-10", amount=-3_000, payee="Leclerc")
    client.post("/api/v1/auth/logout")
    _login_fresh_user(client, session, "erin@example.com")

    trends = client.get(
        "/api/v1/reports/trends", params={"from": "2026-01", "to": "2026-04"}
    ).json()
    performance = client.get("/api/v1/reports/budget-performance").json()

    assert trends["groups"] == []
    assert performance["rows"] == []
