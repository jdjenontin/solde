"""REC-4 — recurring detection end to end.

The guarantee under test is the one that would hurt most if it broke: accepting
a suggestion must not backfill history. Everything else here is about staying
quiet — about a series already declared, and about one the user said no to.
"""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlmodel import Session

from app import jobs
from app.core.security import hash_password
from app.models.user import User
from app.services import transactions as transactions_service
from app.services.schedules import today


def _sweep(session: Session) -> list[dict]:
    """One run of the in-process `auto_post` job, as the register would show it."""
    posted = jobs.auto_post_all_users(session)
    return [t.model_dump(mode="json") for t in transactions_service.to_reads(session, posted)]


def _login_fresh_user(client: TestClient, session: Session, email: str) -> None:
    session.add(User(email=email, password_hash=hash_password("s3cret!")))
    session.commit()
    assert (
        client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"}).status_code
        == 200
    )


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


def _charge(client: TestClient, account: str, category: str, *, days_ago: int, amount: int) -> None:
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account,
            "date": (today() - timedelta(days=days_ago)).isoformat(),
            "amount": amount,
            "type": "EXPENSE",
            "category_id": category,
            "payee_name": "Netflix",
            "description": "CB NETFLIX",
        },
    )
    assert response.status_code == 201, response.text


def _monthly_history(
    client: TestClient, account: str, category: str, *, months: int = 5, amount: int = -1349
) -> None:
    """`months` charges roughly 30 days apart, the most recent one this week."""
    for index in range(months):
        _charge(client, account, category, days_ago=3 + 30 * index, amount=amount)


def _setup(client: TestClient, session: Session, email: str) -> tuple[str, str]:
    _login_fresh_user(client, session, email)
    return _make_account(client), _make_category(client, name="Abonnements")


def _suggestions(client: TestClient) -> list[dict]:
    response = client.get("/api/v1/schedules/suggestions")
    assert response.status_code == 200, response.text
    return response.json()["suggestions"]


class TestDetection:
    def test_a_monthly_charge_is_suggested(self, client: TestClient, session: Session) -> None:
        account, category = _setup(client, session, "alice@example.com")
        _monthly_history(client, account, category)

        suggestions = _suggestions(client)

        assert len(suggestions) == 1
        suggestion = suggestions[0]
        assert suggestion["type"] == "EXPENSE"
        assert suggestion["account_id"] == account
        assert suggestion["category_id"] == category
        assert suggestion["label"] == "Netflix"
        assert suggestion["amount"] == -1349
        assert suggestion["occurrences"] == 5
        assert suggestion["rrule"].startswith("RRULE:FREQ=MONTHLY")
        assert suggestion["occurrences_per_year"] == 12
        assert suggestion["monthly_cost"] == -1349
        assert 0 < suggestion["confidence"] <= 1

    def test_the_suggested_series_starts_in_the_future(
        self, client: TestClient, session: Session
    ) -> None:
        """`dtstart` is the *next* expected occurrence. A schedule seeded with
        the first observed one would have `auto_post` re-post months the bank
        already recorded."""
        account, category = _setup(client, session, "bob@example.com")
        _monthly_history(client, account, category)

        suggestion = _suggestions(client)[0]

        assert suggestion["dtstart"] == suggestion["next_expected_date"]
        assert suggestion["dtstart"] > today().isoformat()

    def test_accepting_a_suggestion_posts_nothing_retroactively(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "carol@example.com")
        _monthly_history(client, account, category)
        suggestion = _suggestions(client)[0]
        balance_before = client.get(f"/api/v1/accounts/{account}").json()["balance"]

        created = client.post(
            "/api/v1/schedules",
            json={
                "account_id": suggestion["account_id"],
                "amount": suggestion["amount"],
                "type": suggestion["type"],
                "category_id": suggestion["category_id"],
                "description": suggestion["description"],
                "rrule": suggestion["rrule"],
                "dtstart": suggestion["dtstart"],
                # Worst case on purpose: the sweep would fire immediately if
                # the series started in the past.
                "auto_post": True,
            },
        )
        assert created.status_code == 201, created.text
        assert created.json()["next_due_date"] == suggestion["next_expected_date"]

        assert _sweep(session) == []
        assert client.get(f"/api/v1/accounts/{account}").json()["balance"] == balance_before

    def test_a_declared_series_is_not_suggested_again(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "dave@example.com")
        _monthly_history(client, account, category)
        suggestion = _suggestions(client)[0]

        client.post(
            "/api/v1/schedules",
            json={
                "account_id": account,
                "amount": suggestion["amount"],
                "type": "EXPENSE",
                "category_id": category,
                "payee_name": "Netflix",
                "rrule": suggestion["rrule"],
                "dtstart": suggestion["dtstart"],
            },
        )

        assert _suggestions(client) == []

    def test_erratic_spending_is_not_a_suggestion(
        self, client: TestClient, session: Session
    ) -> None:
        """A shop visited often, for different amounts: frequent, not
        recurring."""
        account, category = _setup(client, session, "erin@example.com")
        for days_ago, amount in [(2, -4210), (11, -8790), (23, -3105), (26, -11250), (40, -6640)]:
            _charge(client, account, category, days_ago=days_ago, amount=amount)

        assert _suggestions(client) == []

    def test_two_charges_are_not_yet_a_pattern(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "frank@example.com")
        _monthly_history(client, account, category, months=2)

        assert _suggestions(client) == []

    def test_suggestions_are_scoped_to_their_user(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "gina@example.com")
        _monthly_history(client, account, category)
        assert len(_suggestions(client)) == 1

        _login_fresh_user(client, session, "henri@example.com")
        assert _suggestions(client) == []


class TestDismissal:
    def test_dismissing_hides_a_suggestion_and_the_undo_brings_it_back(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "iris@example.com")
        _monthly_history(client, account, category)
        signature = _suggestions(client)[0]["signature"]

        assert (
            client.post(f"/api/v1/schedules/suggestions/{signature}/dismiss").status_code == 204
        )
        assert _suggestions(client) == []

        assert (
            client.delete(f"/api/v1/schedules/suggestions/{signature}/dismiss").status_code == 204
        )
        assert len(_suggestions(client)) == 1

    def test_dismissing_twice_is_the_same_no(
        self, client: TestClient, session: Session
    ) -> None:
        """The unique index would reject a second row; the endpoint must not
        turn a double-click into a 409."""
        account, category = _setup(client, session, "jules@example.com")
        _monthly_history(client, account, category)
        signature = _suggestions(client)[0]["signature"]

        client.post(f"/api/v1/schedules/suggestions/{signature}/dismiss")
        assert (
            client.post(f"/api/v1/schedules/suggestions/{signature}/dismiss").status_code == 204
        )
        assert _suggestions(client) == []

    def test_a_dismissal_survives_new_charges_in_the_same_series(
        self, client: TestClient, session: Session
    ) -> None:
        """The signature is the group, not the evidence — otherwise next
        month's charge would resurrect a suggestion the user rejected."""
        account, category = _setup(client, session, "kim@example.com")
        _monthly_history(client, account, category)
        signature = _suggestions(client)[0]["signature"]
        client.post(f"/api/v1/schedules/suggestions/{signature}/dismiss")

        _charge(client, account, category, days_ago=0, amount=-1349)

        assert _suggestions(client) == []
