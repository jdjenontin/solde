"""DASH-11 — the insights feed.

Read at a fixed `as_of` rather than the real today, because the month-to-date
producers depend on how much of the month has gone: a suite run on the 3rd
would otherwise assert different things from one run on the 28th.
"""

from datetime import date

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User
from app.repositories.users import UserRepository
from app.services import insights as insights_service

AS_OF = date(2026, 6, 15)  # halfway through a 30-day month


def _login_fresh_user(client: TestClient, session: Session, email: str) -> User:
    session.add(User(email=email, password_hash=hash_password("s3cret!")))
    session.commit()
    assert (
        client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"}).status_code
        == 200
    )
    user = UserRepository(session).get_by_email(email)
    assert user is not None
    return user


def _make_account(client: TestClient, *, opening_balance: int = 500000) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte courant",
            "type": "CHECKING",
            "opening_balance": opening_balance,
            "opening_date": "2020-01-01",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _make_category(client: TestClient, *, name: str, type_: str = "EXPENSE") -> str:
    response = client.post("/api/v1/categories", json={"name": name, "type": type_})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _spend(client: TestClient, account: str, category: str, *, on: date, amount: int) -> None:
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account,
            "date": on.isoformat(),
            "amount": amount,
            "type": "EXPENSE",
            "category_id": category,
            "description": "Restaurant",
        },
    )
    assert response.status_code == 201, response.text


def _history(
    client: TestClient, account: str, category: str, *, monthly: int, months: tuple[int, ...]
) -> None:
    for month in months:
        _spend(client, account, category, on=date(2026, month, 10), amount=monthly)


def _kinds(feed) -> list[str]:
    return [insight.kind.value for insight in feed.insights]


def _by_kind(feed, kind: str):
    return next(i for i in feed.insights if i.kind.value == kind)


class TestSpendingTrend:
    def test_spending_above_the_prorated_average_warns(
        self, client: TestClient, session: Session
    ) -> None:
        """"Restaurants +40 % vs your average" — the headline insight. Half the
        month gone, so half the average is the fair comparison."""
        user = _login_fresh_user(client, session, "alice@example.com")
        account = _make_account(client)
        restaurants = _make_category(client, name="Restaurants")
        _history(client, account, restaurants, monthly=-10000, months=(3, 4, 5))
        _spend(client, account, restaurants, on=date(2026, 6, 2), amount=-12000)

        feed = insights_service.feed(session, user, as_of=AS_OF)

        insight = _by_kind(feed, "SPENDING_UP")
        assert insight.subject == "Restaurants"
        assert insight.severity.value == "WARNING"
        assert insight.amount == -12000
        assert insight.baseline == -5000  # −100 € average, halfway through
        assert insight.delta_pct == 140
        assert insight.period == "2026-06"
        assert feed.month == "2026-06"

    def test_spending_below_it_is_good_news_not_a_warning(
        self, client: TestClient, session: Session
    ) -> None:
        """The money-colour rule reaches the feed too: only one direction is a
        warning."""
        user = _login_fresh_user(client, session, "bob@example.com")
        account = _make_account(client)
        restaurants = _make_category(client, name="Restaurants")
        _history(client, account, restaurants, monthly=-20000, months=(3, 4, 5))
        _spend(client, account, restaurants, on=date(2026, 6, 2), amount=-1000)

        feed = insights_service.feed(session, user, as_of=AS_OF)

        insight = _by_kind(feed, "SPENDING_DOWN")
        assert insight.severity.value == "INFO"
        assert insight.delta_pct == -90

    def test_two_months_of_history_says_nothing(
        self, client: TestClient, session: Session
    ) -> None:
        user = _login_fresh_user(client, session, "carol@example.com")
        account = _make_account(client)
        restaurants = _make_category(client, name="Restaurants")
        _history(client, account, restaurants, monthly=-10000, months=(4, 5))
        _spend(client, account, restaurants, on=date(2026, 6, 2), amount=-50000)

        feed = insights_service.feed(session, user, as_of=AS_OF)

        assert "SPENDING_UP" not in _kinds(feed)

    def test_a_small_absolute_difference_is_not_news(
        self, client: TestClient, session: Session
    ) -> None:
        """+150 % of a €4 habit is still €6."""
        user = _login_fresh_user(client, session, "dave@example.com")
        account = _make_account(client)
        coffee = _make_category(client, name="Café")
        _history(client, account, coffee, monthly=-400, months=(3, 4, 5))
        _spend(client, account, coffee, on=date(2026, 6, 2), amount=-1000)

        feed = insights_service.feed(session, user, as_of=AS_OF)

        assert "SPENDING_UP" not in _kinds(feed)

    def test_early_in_the_month_it_stays_quiet(
        self, client: TestClient, session: Session
    ) -> None:
        """One big shop on the 2nd is not a trend."""
        user = _login_fresh_user(client, session, "erin@example.com")
        account = _make_account(client)
        restaurants = _make_category(client, name="Restaurants")
        _history(client, account, restaurants, monthly=-10000, months=(3, 4, 5))
        _spend(client, account, restaurants, on=date(2026, 6, 1), amount=-40000)

        feed = insights_service.feed(session, user, as_of=date(2026, 6, 3))

        assert "SPENDING_UP" not in _kinds(feed)


class TestOverspent:
    def test_a_negative_envelope_is_reported(
        self, client: TestClient, session: Session
    ) -> None:
        user = _login_fresh_user(client, session, "frank@example.com")
        account = _make_account(client)
        courses = _make_category(client, name="Courses")
        client.put(
            f"/api/v1/budget/2026-06/categories/{courses}", json={"assigned_amount": 10000}
        )
        _spend(client, account, courses, on=date(2026, 6, 4), amount=-25000)

        feed = insights_service.feed(session, user, as_of=AS_OF)

        insight = _by_kind(feed, "OVERSPENT")
        assert insight.subject == "Courses"
        assert insight.amount == -15000
        assert insight.severity.value == "WARNING"

    def test_warnings_come_before_the_rest(
        self, client: TestClient, session: Session
    ) -> None:
        user = _login_fresh_user(client, session, "gina@example.com")
        account = _make_account(client)
        courses = _make_category(client, name="Courses")
        restaurants = _make_category(client, name="Restaurants")
        client.put(
            f"/api/v1/budget/2026-06/categories/{courses}", json={"assigned_amount": 10000}
        )
        _spend(client, account, courses, on=date(2026, 6, 4), amount=-25000)
        _history(client, account, restaurants, monthly=-20000, months=(3, 4, 5))
        _spend(client, account, restaurants, on=date(2026, 6, 2), amount=-1000)

        feed = insights_service.feed(session, user, as_of=AS_OF)

        severities = [i.severity.value for i in feed.insights]
        assert severities == sorted(severities, key=lambda s: 0 if s == "WARNING" else 1)


class TestEndpoint:
    def test_a_quiet_ledger_produces_an_empty_feed(
        self, client: TestClient, session: Session
    ) -> None:
        """Saying nothing is a valid answer — a feed of noise is what makes
        people stop reading it."""
        _login_fresh_user(client, session, "henri@example.com")
        _make_account(client)

        response = client.get("/api/v1/reports/insights")

        assert response.status_code == 200, response.text
        assert response.json()["insights"] == []

    def test_it_requires_a_session(self, client: TestClient, session: Session) -> None:
        client.post("/api/v1/auth/logout")
        assert client.get("/api/v1/reports/insights").status_code == 401
