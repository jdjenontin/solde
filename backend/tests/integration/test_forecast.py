"""v2.1 foresight — `/reports/forecast` (DASH-10, BUD-9) and
`/reports/subscriptions` (REC-5).

The invariants under test: a projection counts each euro **once** (a posted
occurrence is in the balance, not in the projection, and a scheduled bill is
never also in the spending average), and safe-to-spend never counts money that
hasn't arrived.
"""

import calendar
from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User
from app.services.schedules import today

MONTHLY = "RRULE:FREQ=MONTHLY"
YEARLY = "RRULE:FREQ=YEARLY"


def _login_fresh_user(client: TestClient, session: Session, email: str) -> None:
    session.add(User(email=email, password_hash=hash_password("s3cret!")))
    session.commit()
    assert (
        client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"}).status_code
        == 200
    )


def _make_account(client: TestClient, *, opening_balance: int = 100000, on_budget: bool = True) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte courant" if on_budget else "Épargne hors budget",
            "type": "CHECKING" if on_budget else "SAVINGS",
            "opening_balance": opening_balance,
            "opening_date": "2020-01-01",
            "on_budget": on_budget,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _make_category(client: TestClient, *, name: str, type_: str = "EXPENSE") -> str:
    response = client.post("/api/v1/categories", json={"name": name, "type": type_})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _make_schedule(client: TestClient, **body) -> dict:
    response = client.post("/api/v1/schedules", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _transaction(client: TestClient, **body) -> dict:
    response = client.post("/api/v1/transactions", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _forecast(client: TestClient, *, until: date | None = None) -> dict:
    query = f"?until={until.isoformat()}" if until else ""
    response = client.get(f"/api/v1/reports/forecast{query}")
    assert response.status_code == 200, response.text
    return response.json()


def _point(report: dict, day: date) -> dict:
    return next(p for p in report["points"] if p["date"] == day.isoformat())


def _month_end(day: date) -> date:
    return date(day.year, day.month, calendar.monthrange(day.year, day.month)[1])


class TestForecast:
    def test_it_starts_from_todays_real_balance(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        _make_account(client, opening_balance=250000)

        report = _forecast(client)

        assert report["as_of"] == today().isoformat()
        assert report["starting_balance"] == 250000
        assert report["points"][0]["balance"] == 250000
        # Day zero is an anchor, not a projection: today's spending already
        # happened and is in the balance.
        assert report["points"][0]["average_delta"] == 0
        assert len(report["points"]) == 91  # today + 90 projected days

    def test_a_pending_bill_lowers_the_projection_on_its_date(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "bob@example.com")
        account = _make_account(client, opening_balance=100000)
        category = _make_category(client, name="Loyer")
        due = today() + timedelta(days=5)
        _make_schedule(
            client,
            account_id=account,
            amount=-85000,
            type="EXPENSE",
            category_id=category,
            rrule=MONTHLY,
            dtstart=due.isoformat(),
            description="Loyer",
        )

        report = _forecast(client, until=today() + timedelta(days=10))

        assert _point(report, due)["scheduled_delta"] == -85000
        assert _point(report, due)["balance"] == 15000
        assert report["scheduled_total"] == -85000
        assert report["ending_balance"] == 15000

    def test_a_posted_occurrence_is_not_counted_twice(
        self, client: TestClient, session: Session
    ) -> None:
        """It is already in the balance; projecting it again would charge the
        rent twice."""
        _login_fresh_user(client, session, "carol@example.com")
        account = _make_account(client, opening_balance=100000)
        category = _make_category(client, name="Loyer")
        due = today() + timedelta(days=5)
        schedule = _make_schedule(
            client,
            account_id=account,
            amount=-85000,
            type="EXPENSE",
            category_id=category,
            rrule=MONTHLY,
            dtstart=due.isoformat(),
        )

        posted = client.post(
            f"/api/v1/schedules/{schedule['id']}/post", json={"date": due.isoformat()}
        )
        assert posted.status_code == 201, posted.text

        report = _forecast(client, until=today() + timedelta(days=10))

        assert report["scheduled_total"] == 0
        # The row is dated in the future, so it lands in the ledger component
        # on its own day rather than in today's balance.
        assert report["starting_balance"] == 100000
        assert _point(report, due)["ledger_delta"] == -85000
        assert report["ending_balance"] == 15000

    def test_an_overdue_bill_still_has_to_be_paid(
        self, client: TestClient, session: Session
    ) -> None:
        """Dated today and unposted: it is money that hasn't left yet, so it
        lands on the first projected day instead of vanishing."""
        _login_fresh_user(client, session, "dave@example.com")
        account = _make_account(client, opening_balance=100000)
        category = _make_category(client, name="Loyer")
        _make_schedule(
            client,
            account_id=account,
            amount=-30000,
            type="EXPENSE",
            category_id=category,
            rrule=MONTHLY,
            dtstart=today().isoformat(),
        )

        report = _forecast(client, until=today() + timedelta(days=3))

        assert report["points"][0]["balance"] == 100000
        assert _point(report, today() + timedelta(days=1))["scheduled_delta"] == -30000
        assert report["ending_balance"] == 70000

    def test_it_warns_about_the_low_point(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "erin@example.com")
        account = _make_account(client, opening_balance=50000)
        category = _make_category(client, name="Loyer")
        due = today() + timedelta(days=4)
        _make_schedule(
            client,
            account_id=account,
            amount=-85000,
            type="EXPENSE",
            category_id=category,
            rrule=MONTHLY,
            dtstart=due.isoformat(),
        )

        report = _forecast(client, until=today() + timedelta(days=8))

        assert report["first_negative_date"] == due.isoformat()
        assert report["low_point"]["date"] == due.isoformat()
        assert report["low_point"]["balance"] == -35000

    def test_the_spending_average_ignores_scheduled_items(
        self, client: TestClient, session: Session
    ) -> None:
        """Recurring items are projected from their recurrence; counting them
        in the average too would charge every bill twice."""
        _login_fresh_user(client, session, "frank@example.com")
        account = _make_account(client, opening_balance=1000000)
        category = _make_category(client, name="Courses")
        now = today()
        # One everyday expense, sized so the month-to-date rate is exactly
        # -10,00 € a day whatever day the suite runs on.
        _transaction(
            client,
            account_id=account,
            date=now.isoformat(),
            amount=-1000 * now.day,
            type="EXPENSE",
            category_id=category,
        )
        schedule = _make_schedule(
            client,
            account_id=account,
            amount=-50000,
            type="EXPENSE",
            category_id=category,
            rrule=MONTHLY,
            dtstart=now.isoformat(),
        )
        client.post(f"/api/v1/schedules/{schedule['id']}/post", json={"date": now.isoformat()})

        report = _forecast(client, until=now + timedelta(days=4))

        assert report["average_daily_rate"] == -1000
        assert report["average_lookback_months"] == 1
        assert report["average_total"] == -4000
        assert all(p["average_delta"] == -1000 for p in report["points"][1:])

    def test_no_history_forecasts_bills_only(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "grace@example.com")
        _make_account(client, opening_balance=100000)

        report = _forecast(client, until=today() + timedelta(days=5))

        assert report["average_daily_rate"] == 0
        assert report["average_lookback_months"] == 0
        assert report["ending_balance"] == 100000

    def test_off_budget_accounts_are_left_out(
        self, client: TestClient, session: Session
    ) -> None:
        """The forecast projects the same pool the budget calls on-budget, so
        savings held aside don't inflate what looks spendable."""
        _login_fresh_user(client, session, "helen@example.com")
        on_budget = _make_account(client, opening_balance=100000)
        _make_account(client, opening_balance=900000, on_budget=False)

        report = _forecast(client, until=today() + timedelta(days=2))

        assert report["starting_balance"] == 100000
        assert report["account_ids"] == [on_budget]

    def test_the_horizon_is_bounded(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "ivan@example.com")
        _make_account(client)

        past = client.get(f"/api/v1/reports/forecast?until={(today() - timedelta(days=1))}")
        assert past.status_code == 422

        far = client.get(f"/api/v1/reports/forecast?until={(today() + timedelta(days=400))}")
        assert far.status_code == 422

    def test_it_requires_authentication(self, client: TestClient) -> None:
        assert client.get("/api/v1/reports/forecast").status_code == 401


class TestSafeToSpend:
    def test_it_is_the_on_budget_balance_minus_the_bills_still_due(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "judith@example.com")
        account = _make_account(client, opening_balance=100000)
        category = _make_category(client, name="Loyer")
        now = today()
        _make_schedule(
            client,
            account_id=account,
            amount=-30000,
            type="EXPENSE",
            category_id=category,
            rrule=MONTHLY,
            dtstart=now.isoformat(),
        )

        safe = _forecast(client)["safe_to_spend"]

        days_remaining = (_month_end(now) - now).days + 1
        assert safe["month"] == now.strftime("%Y-%m")
        assert safe["on_budget_balance"] == 100000
        assert safe["upcoming_bills"] == -30000
        assert safe["safe_to_spend"] == 70000
        assert safe["days_remaining"] == days_remaining
        assert safe["per_day"] == 70000 // days_remaining

    def test_expected_income_is_reported_but_never_counted(
        self, client: TestClient, session: Session
    ) -> None:
        """Money that hasn't arrived is exactly what makes a "safe" figure
        unsafe."""
        _login_fresh_user(client, session, "karl@example.com")
        account = _make_account(client, opening_balance=100000)
        income_category = _make_category(client, name="Salaire", type_="INCOME")
        _make_schedule(
            client,
            account_id=account,
            amount=250000,
            type="INCOME",
            category_id=income_category,
            rrule=MONTHLY,
            dtstart=today().isoformat(),
        )

        safe = _forecast(client)["safe_to_spend"]

        assert safe["upcoming_income"] == 250000
        assert safe["safe_to_spend"] == 100000

    def test_it_agrees_with_the_budget_screen(
        self, client: TestClient, session: Session
    ) -> None:
        """Built from the budget's own figures, so the two can never disagree:
        `ready_to_assign + Σ available` *is* the on-budget balance."""
        _login_fresh_user(client, session, "laure@example.com")
        account = _make_account(client, opening_balance=100000)
        category = _make_category(client, name="Courses")
        month = today().strftime("%Y-%m")
        assert (
            client.put(
                f"/api/v1/budget/{month}/categories/{category}",
                json={"assigned_amount": 40000},
            ).status_code
            == 200
        )
        _transaction(
            client,
            account_id=account,
            date=today().isoformat(),
            amount=-15000,
            type="EXPENSE",
            category_id=category,
        )

        budget = client.get(f"/api/v1/budget/{month}").json()
        safe = _forecast(client)["safe_to_spend"]

        assert safe["ready_to_assign"] == budget["ready_to_assign"]
        assert safe["total_available"] == budget["total_available"]
        assert safe["on_budget_balance"] == budget["ready_to_assign"] + budget["total_available"]
        assert safe["safe_to_spend"] == 85000


class TestSubscriptions:
    def _subscriptions(self, client: TestClient) -> dict:
        response = client.get("/api/v1/reports/subscriptions")
        assert response.status_code == 200, response.text
        return response.json()

    def test_costs_are_normalised_to_a_monthly_figure(
        self, client: TestClient, session: Session
    ) -> None:
        """A yearly plan and a monthly one only become comparable once both are
        expressed per month."""
        _login_fresh_user(client, session, "marc@example.com")
        account = _make_account(client)
        category = _make_category(client, name="Abonnements")
        _make_schedule(
            client,
            account_id=account,
            amount=-1099,
            type="EXPENSE",
            category_id=category,
            rrule=MONTHLY,
            dtstart="2026-01-05",
            description="Streaming",
        )
        _make_schedule(
            client,
            account_id=account,
            amount=-9900,
            type="EXPENSE",
            category_id=category,
            rrule=YEARLY,
            dtstart="2026-03-01",
            description="Nom de domaine",
        )

        report = self._subscriptions(client)
        by_name = {s["description"]: s for s in report["subscriptions"]}

        assert by_name["Streaming"]["occurrences_per_year"] == 12
        assert by_name["Streaming"]["annual_cost"] == -13188
        assert by_name["Streaming"]["monthly_cost"] == -1099
        assert by_name["Nom de domaine"]["occurrences_per_year"] == 1
        assert by_name["Nom de domaine"]["monthly_cost"] == -825
        assert report["total_monthly"] == -1924
        assert report["total_annual"] == -23088
        # Costliest first.
        assert report["subscriptions"][0]["description"] == "Streaming"

    def test_a_yearly_charge_counts_once_a_year(
        self, client: TestClient, session: Session
    ) -> None:
        """The year window is inclusive at both ends, so it has to be 365 days
        wide and not 366 — otherwise an anniversary charge falling on today is
        counted at both ends and the annual cost doubles."""
        _login_fresh_user(client, session, "sophie@example.com")
        account = _make_account(client)
        category = _make_category(client, name="Abonnements")
        _make_schedule(
            client,
            account_id=account,
            amount=-9900,
            type="EXPENSE",
            category_id=category,
            rrule=YEARLY,
            dtstart=today().isoformat(),
            description="Nom de domaine",
        )
        _make_schedule(
            client,
            account_id=account,
            amount=-1000,
            type="EXPENSE",
            category_id=category,
            rrule="RRULE:FREQ=MONTHLY;INTERVAL=6",
            dtstart=today().isoformat(),
            description="Semestriel",
        )

        by_name = {
            s["description"]: s for s in self._subscriptions(client)["subscriptions"]
        }

        assert by_name["Nom de domaine"]["occurrences_per_year"] == 1
        assert by_name["Nom de domaine"]["annual_cost"] == -9900
        assert by_name["Semestriel"]["occurrences_per_year"] == 2

    def test_a_price_increase_is_flagged_from_what_was_actually_charged(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "nadia@example.com")
        account = _make_account(client)
        category = _make_category(client, name="Abonnements")
        schedule = _make_schedule(
            client,
            account_id=account,
            amount=-1299,
            type="EXPENSE",
            category_id=category,
            rrule=MONTHLY,
            dtstart="2026-01-05",
            description="Streaming",
            payee_name="Netflix",
        )
        payee_id = schedule["payee_id"]
        # The bank's own copies, as the importer would file them: same payee,
        # no schedule link.
        for day, amount in (("2026-05-05", -999), ("2026-06-05", -999), ("2026-07-05", -1299)):
            _transaction(
                client,
                account_id=account,
                date=day,
                amount=amount,
                type="EXPENSE",
                category_id=category,
                payee_id=payee_id,
            )

        subscription = self._subscriptions(client)["subscriptions"][0]

        assert subscription["charge_count"] == 3
        assert subscription["last_charged_date"] == "2026-07-05"
        assert subscription["last_charged_amount"] == -1299
        # The most recent *different* amount, not simply the previous charge:
        # two identical months in a row are not a price change.
        assert subscription["previous_amount"] == -999
        assert subscription["price_change"] == 300
        assert subscription["price_increased"] is True

    def test_a_steady_price_reports_no_change(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "omar@example.com")
        account = _make_account(client)
        category = _make_category(client, name="Abonnements")
        schedule = _make_schedule(
            client,
            account_id=account,
            amount=-1099,
            type="EXPENSE",
            category_id=category,
            rrule=MONTHLY,
            dtstart="2026-01-05",
            payee_name="Spotify",
        )
        for day in ("2026-05-05", "2026-06-05"):
            _transaction(
                client,
                account_id=account,
                date=day,
                amount=-1099,
                type="EXPENSE",
                category_id=category,
                payee_id=schedule["payee_id"],
            )

        subscription = self._subscriptions(client)["subscriptions"][0]

        assert subscription["previous_amount"] is None
        assert subscription["price_change"] is None
        assert subscription["price_increased"] is False

    def test_income_schedules_are_not_subscriptions(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "paula@example.com")
        account = _make_account(client)
        _make_schedule(
            client,
            account_id=account,
            amount=300000,
            type="INCOME",
            category_id=_make_category(client, name="Salaire", type_="INCOME"),
            rrule=MONTHLY,
            dtstart="2026-01-01",
            description="Salaire",
        )

        assert self._subscriptions(client)["subscriptions"] == []

    def test_a_paused_subscription_is_listed_but_costs_nothing(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "quentin@example.com")
        account = _make_account(client)
        category = _make_category(client, name="Abonnements")
        schedule = _make_schedule(
            client,
            account_id=account,
            amount=-1099,
            type="EXPENSE",
            category_id=category,
            rrule=MONTHLY,
            dtstart="2026-01-05",
            description="Streaming",
        )
        assert (
            client.patch(
                f"/api/v1/schedules/{schedule['id']}", json={"is_active": False}
            ).status_code
            == 200
        )

        report = self._subscriptions(client)

        assert report["subscriptions"][0]["is_active"] is False
        assert report["subscriptions"][0]["monthly_cost"] == 0
        assert report["total_monthly"] == 0

    def test_it_requires_authentication(self, client: TestClient) -> None:
        assert client.get("/api/v1/reports/subscriptions").status_code == 401
