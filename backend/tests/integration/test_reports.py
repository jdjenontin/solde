"""DASH-2 (net-worth trend) and DASH-3 (monthly cash flow)."""

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User
from app.services import schedules as schedules_service


def _login_fresh_user(client: TestClient, session: Session, email: str) -> None:
    session.add(User(email=email, password_hash=hash_password("s3cret!")))
    session.commit()
    assert (
        client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"}).status_code
        == 200
    )


def _make_account(
    client: TestClient,
    *,
    name: str = "Compte courant",
    type_: str = "CHECKING",
    opening_balance: int = 0,
    opening_date: str = "2026-01-01",
    is_liability: bool = False,
) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": name,
            "type": type_,
            "opening_balance": opening_balance,
            "opening_date": opening_date,
            "is_liability": is_liability,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _make_category(client: TestClient, *, name: str, type_: str) -> str:
    response = client.post("/api/v1/categories", json={"name": name, "type": type_})
    assert response.status_code == 201
    return response.json()["id"]


def _transaction(
    client: TestClient, *, account_id: str, category_id: str, date: str, amount: int, type_: str
) -> None:
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": date,
            "amount": amount,
            "type": type_,
            "category_id": category_id,
        },
    )
    assert response.status_code == 201, response.text


def _cash_flow(client: TestClient, *, from_: str, to: str) -> dict:
    response = client.get(f"/api/v1/reports/cash-flow?from={from_}&to={to}")
    assert response.status_code == 200, response.text
    return response.json()


def _net_worth(client: TestClient, *, from_: str, to: str) -> dict:
    response = client.get(f"/api/v1/reports/net-worth?from={from_}&to={to}")
    assert response.status_code == 200, response.text
    return response.json()


class TestCashFlow:
    def test_income_expense_and_net_per_month(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        account = _make_account(client)
        salary = _make_category(client, name="Salaire", type_="INCOME")
        groceries = _make_category(client, name="Courses", type_="EXPENSE")

        _transaction(
            client,
            account_id=account,
            category_id=salary,
            date="2026-03-01",
            amount=300000,
            type_="INCOME",
        )
        _transaction(
            client,
            account_id=account,
            category_id=groceries,
            date="2026-03-12",
            amount=-45000,
            type_="EXPENSE",
        )
        _transaction(
            client,
            account_id=account,
            category_id=groceries,
            date="2026-04-02",
            amount=-30000,
            type_="EXPENSE",
        )

        report = _cash_flow(client, from_="2026-02", to="2026-04")
        by_period = {p["period"]: p for p in report["periods"]}

        # Months with no ledger activity are still emitted, so a chart's axis
        # has no holes in it.
        assert [p["period"] for p in report["periods"]] == ["2026-02", "2026-03", "2026-04"]
        assert by_period["2026-02"] == {
            "period": "2026-02",
            "income": 0,
            "expense": 0,
            "net": 0,
        }
        assert by_period["2026-03"]["income"] == 300000
        assert by_period["2026-03"]["expense"] == -45000
        assert by_period["2026-03"]["net"] == 255000
        assert by_period["2026-04"]["net"] == -30000

        assert report["total_income"] == 300000
        assert report["total_expense"] == -75000
        assert report["total_net"] == 225000

    def test_transfers_are_not_income_or_expense(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "bob@example.com")
        checking = _make_account(client, name="Courant")
        savings = _make_account(client, name="Livret", type_="SAVINGS")

        response = client.post(
            "/api/v1/transfers",
            json={
                "from_account_id": checking,
                "to_account_id": savings,
                "date": "2026-03-10",
                "amount": 50000,
            },
        )
        assert response.status_code == 201, response.text

        report = _cash_flow(client, from_="2026-03", to="2026-03")
        assert report["total_income"] == 0
        assert report["total_expense"] == 0
        assert report["total_net"] == 0

    def test_off_budget_accounts_are_included(self, client: TestClient, session: Session) -> None:
        """Cash flow is money in and out, not budgeted money — an off-budget
        account's income counts."""
        _login_fresh_user(client, session, "carol@example.com")
        response = client.post(
            "/api/v1/accounts",
            json={
                "name": "PEA",
                "type": "INVESTMENT",
                "opening_balance": 0,
                "opening_date": "2026-01-01",
                "on_budget": False,
            },
        )
        assert response.status_code == 201
        dividends = _make_category(client, name="Dividendes", type_="INCOME")

        _transaction(
            client,
            account_id=response.json()["id"],
            category_id=dividends,
            date="2026-03-01",
            amount=12000,
            type_="INCOME",
        )

        assert _cash_flow(client, from_="2026-03", to="2026-03")["total_income"] == 12000

    def test_range_is_validated(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "dave@example.com")

        assert client.get("/api/v1/reports/cash-flow?from=2026-05&to=2026-03").status_code == 422
        assert client.get("/api/v1/reports/cash-flow?from=1990-01&to=2026-03").status_code == 422


class TestNetWorth:
    def test_replay_accumulates_across_months(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "erin@example.com")
        account = _make_account(client, opening_balance=100000)
        salary = _make_category(client, name="Salaire", type_="INCOME")

        _transaction(
            client,
            account_id=account,
            category_id=salary,
            date="2026-02-01",
            amount=200000,
            type_="INCOME",
        )

        report = _net_worth(client, from_="2026-01", to="2026-03")
        points = {p["period"]: p for p in report["points"]}

        assert points["2026-01"]["net_worth"] == 100000
        assert points["2026-02"]["net_worth"] == 300000
        # A month with no movement holds the previous month's balance.
        assert points["2026-03"]["net_worth"] == 300000
        assert points["2026-01"]["as_of"] == "2026-01-31"

    def test_liabilities_are_signed_and_subtract(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "frank@example.com")
        _make_account(client, name="Courant", opening_balance=200000)
        _make_account(
            client,
            name="Carte de crédit",
            type_="CREDIT_CARD",
            opening_balance=-50000,
            is_liability=True,
        )

        point = _net_worth(client, from_="2026-01", to="2026-01")["points"][0]
        assert point["assets"] == 200000
        assert point["liabilities"] == -50000
        assert point["net_worth"] == 150000

    def test_an_account_contributes_nothing_before_it_opened(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "grace@example.com")
        _make_account(client, opening_balance=100000, opening_date="2026-03-15")

        points = {p["period"]: p for p in _net_worth(client, from_="2026-01", to="2026-04")["points"]}
        assert points["2026-02"]["net_worth"] == 0
        assert points["2026-03"]["net_worth"] == 100000
        assert points["2026-04"]["net_worth"] == 100000

    def test_off_budget_accounts_count_towards_net_worth(
        self, client: TestClient, session: Session
    ) -> None:
        """The spine: on-budget accounts feed Ready-to-Assign, *all* accounts
        feed net worth."""
        _login_fresh_user(client, session, "heidi@example.com")
        response = client.post(
            "/api/v1/accounts",
            json={
                "name": "PEA",
                "type": "INVESTMENT",
                "opening_balance": 500000,
                "opening_date": "2026-01-01",
                "on_budget": False,
            },
        )
        assert response.status_code == 201

        assert _net_worth(client, from_="2026-01", to="2026-01")["points"][0]["net_worth"] == 500000

    def test_report_is_scoped_to_the_authenticated_user(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "ivan@example.com")
        _make_account(client, opening_balance=999999)

        _login_fresh_user(client, session, "judy@example.com")
        assert _net_worth(client, from_="2026-01", to="2026-01")["points"][0]["net_worth"] == 0

    def test_reports_require_authentication(self, raw_client: TestClient) -> None:
        assert raw_client.get("/api/v1/reports/net-worth").status_code == 401
        assert raw_client.get("/api/v1/reports/cash-flow").status_code == 401


class TestNetWorthDaily:
    def test_one_point_per_day_moving_on_the_transaction_date(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "kate@example.com")
        account = _make_account(client, opening_balance=100000)
        salary = _make_category(client, name="Salaire", type_="INCOME")
        _transaction(
            client,
            account_id=account,
            category_id=salary,
            date="2026-02-10",
            amount=50000,
            type_="INCOME",
        )

        response = client.get(
            "/api/v1/reports/net-worth", params={"from": "2026-02", "to": "2026-02", "interval": "day"}
        )
        assert response.status_code == 200, response.text
        report = response.json()
        assert report["interval"] == "day"
        points = {p["period"]: p for p in report["points"]}
        assert len(points) == 28
        assert points["2026-02-09"]["net_worth"] == 100000
        assert points["2026-02-10"]["net_worth"] == 150000
        assert points["2026-02-28"]["as_of"] == "2026-02-28"

    def test_daily_points_stop_at_today(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "liam@example.com")
        today = schedules_service.today()

        points = client.get(
            "/api/v1/reports/net-worth",
            params={"from": today.strftime("%Y-%m"), "to": today.strftime("%Y-%m"), "interval": "day"},
        ).json()["points"]
        assert points[-1]["as_of"] == today.isoformat()

    def test_daily_range_is_bounded(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "mona@example.com")
        response = client.get(
            "/api/v1/reports/net-worth", params={"from": "2020-01", "to": "2025-01", "interval": "day"}
        )
        assert response.status_code == 422


class TestNetWorthAccountRules:
    def test_archived_accounts_do_not_count(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "nina@example.com")
        _make_account(client, name="Courant", opening_balance=100000)
        old = _make_account(client, name="Ancien", opening_balance=40000)
        assert client.patch(f"/api/v1/accounts/{old}", json={"is_active": False}).status_code == 200

        assert _net_worth(client, from_="2026-01", to="2026-01")["points"][0]["net_worth"] == 100000

    def test_receivables_are_reported_inside_assets(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "omar@example.com")
        _make_account(client, name="Courant", opening_balance=100000)
        _make_account(client, name="Elie", type_="RECEIVABLE", opening_balance=25000)

        point = _net_worth(client, from_="2026-01", to="2026-01")["points"][0]
        assert point["net_worth"] == 125000
        assert point["receivables"] == 25000


class TestNetWorthCompare:
    def test_balances_and_deltas_per_account(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "paul@example.com")
        account = _make_account(client, name="Courant", opening_balance=100000)
        _make_account(
            client, name="Elie", type_="RECEIVABLE", opening_balance=25000, opening_date="2026-03-01"
        )
        groceries = _make_category(client, name="Courses", type_="EXPENSE")
        _transaction(
            client,
            account_id=account,
            category_id=groceries,
            date="2026-02-15",
            amount=-30000,
            type_="EXPENSE",
        )

        response = client.get(
            "/api/v1/reports/net-worth/compare", params={"date_a": "2026-02-01", "date_b": "2026-03-31"}
        )
        assert response.status_code == 200, response.text
        body = response.json()
        rows = {r["name"]: r for r in body["rows"]}
        assert (rows["Courant"]["balance_a"], rows["Courant"]["balance_b"]) == (100000, 70000)
        assert rows["Courant"]["delta"] == -30000
        # Elie opened after date A, so it contributes nothing there.
        assert (rows["Elie"]["balance_a"], rows["Elie"]["delta"]) == (0, 25000)
        assert (body["net_worth_a"], body["net_worth_b"]) == (100000, 95000)
        assert (body["receivables_a"], body["receivables_b"]) == (0, 25000)

    def test_totals_match_the_daily_chart(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "quinn@example.com")
        account = _make_account(client, opening_balance=100000)
        salary = _make_category(client, name="Salaire", type_="INCOME")
        _transaction(
            client,
            account_id=account,
            category_id=salary,
            date="2026-02-10",
            amount=50000,
            type_="INCOME",
        )

        chart = client.get(
            "/api/v1/reports/net-worth", params={"from": "2026-02", "to": "2026-02", "interval": "day"}
        ).json()
        by_day = {p["as_of"]: p["net_worth"] for p in chart["points"]}
        body = client.get(
            "/api/v1/reports/net-worth/compare", params={"date_a": "2026-02-09", "date_b": "2026-02-10"}
        ).json()
        assert body["net_worth_a"] == by_day["2026-02-09"]
        assert body["net_worth_b"] == by_day["2026-02-10"]
