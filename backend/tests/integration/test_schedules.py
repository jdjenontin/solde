"""REC-1/2/3 — recurring transactions end to end.

The two guarantees under test: a schedule moves no money until an occurrence is
posted, and an occurrence posts **at most once**.
"""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlmodel import Session

from app import jobs
from app.core.security import hash_password
from app.models.user import User
from app.services import transactions as transactions_service
from app.services.schedules import today

MONTHLY_1ST = "RRULE:FREQ=MONTHLY;BYMONTHDAY=1"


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
    assert response.status_code == 201
    return response.json()["id"]


def _make_schedule(client: TestClient, **overrides) -> dict:
    body = {
        "account_id": overrides.pop("account_id"),
        "amount": -85000,
        "type": "EXPENSE",
        "rrule": MONTHLY_1ST,
        "dtstart": "2026-01-01",
        "description": "Loyer",
        **overrides,
    }
    response = client.post("/api/v1/schedules", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _balance(client: TestClient, account_id: str) -> int:
    return client.get(f"/api/v1/accounts/{account_id}").json()["balance"]


def _setup(client: TestClient, session: Session, email: str) -> tuple[str, str]:
    _login_fresh_user(client, session, email)
    return _make_account(client), _make_category(client, name="Loyer / Crédit immobilier")


class TestCrud:
    def test_create_caches_the_first_occurrence(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "alice@example.com")

        schedule = _make_schedule(client, account_id=account, category_id=category)

        assert schedule["next_due_date"] == "2026-01-01"
        assert schedule["auto_post"] is False  # REC-2: prompt-to-confirm by default
        assert schedule["is_active"] is True
        assert schedule["last_run_date"] is None
        assert schedule["rrule_label"] == "Tous les mois"

    def test_an_expense_schedule_requires_a_category(
        self, client: TestClient, session: Session
    ) -> None:
        account, _ = _setup(client, session, "bob@example.com")

        response = client.post(
            "/api/v1/schedules",
            json={
                "account_id": account,
                "amount": -85000,
                "type": "EXPENSE",
                "rrule": MONTHLY_1ST,
                "dtstart": "2026-01-01",
            },
        )
        assert response.status_code == 422

    def test_amount_sign_is_validated_like_a_transaction(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "carol@example.com")

        response = client.post(
            "/api/v1/schedules",
            json={
                "account_id": account,
                "amount": 85000,  # positive expense
                "type": "EXPENSE",
                "rrule": MONTHLY_1ST,
                "dtstart": "2026-01-01",
                "category_id": category,
            },
        )
        assert response.status_code == 422

    def test_recurring_transfers_are_rejected(self, client: TestClient, session: Session) -> None:
        account, _ = _setup(client, session, "dave@example.com")

        response = client.post(
            "/api/v1/schedules",
            json={
                "account_id": account,
                "amount": -1000,
                "type": "TRANSFER",
                "rrule": MONTHLY_1ST,
                "dtstart": "2026-01-01",
            },
        )
        assert response.status_code == 422

    def test_an_invalid_rrule_is_rejected_at_save_time(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "erin@example.com")

        response = client.post(
            "/api/v1/schedules",
            json={
                "account_id": account,
                "amount": -85000,
                "type": "EXPENSE",
                "rrule": "FREQ=NEVER",
                "dtstart": "2026-01-01",
                "category_id": category,
            },
        )
        assert response.status_code == 422

    def test_editing_the_rule_recomputes_the_next_occurrence(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "frank@example.com")
        schedule = _make_schedule(client, account_id=account, category_id=category)

        response = client.patch(
            f"/api/v1/schedules/{schedule['id']}",
            json={"rrule": "RRULE:FREQ=MONTHLY;BYMONTHDAY=15"},
        )
        assert response.status_code == 200
        assert response.json()["next_due_date"] == "2026-01-15"

    def test_pausing_keeps_the_schedule(self, client: TestClient, session: Session) -> None:
        account, category = _setup(client, session, "grace@example.com")
        schedule = _make_schedule(client, account_id=account, category_id=category)

        paused = client.patch(f"/api/v1/schedules/{schedule['id']}", json={"is_active": False})
        assert paused.status_code == 200
        assert paused.json()["is_active"] is False
        # Paused, not exhausted — the series still knows where it stands.
        assert paused.json()["next_due_date"] == "2026-01-01"

    def test_deleting_a_schedule_keeps_its_posted_transactions(
        self, client: TestClient, session: Session
    ) -> None:
        """Posted occurrences are real money that really moved; only the
        provenance link goes."""
        account, category = _setup(client, session, "heidi@example.com")
        schedule = _make_schedule(client, account_id=account, category_id=category)
        posted = client.post(f"/api/v1/schedules/{schedule['id']}/post").json()

        assert client.delete(f"/api/v1/schedules/{schedule['id']}").status_code == 204

        transaction = client.get(f"/api/v1/transactions/{posted['id']}")
        assert transaction.status_code == 200
        assert transaction.json()["scheduled_id"] is None
        assert _balance(client, account) == 500000 - 85000

    def test_schedules_are_scoped_to_the_user(self, client: TestClient, session: Session) -> None:
        account, category = _setup(client, session, "ivan@example.com")
        schedule = _make_schedule(client, account_id=account, category_id=category)

        _login_fresh_user(client, session, "judy@example.com")
        assert client.get("/api/v1/schedules").json() == []
        assert client.get(f"/api/v1/schedules/{schedule['id']}").status_code == 404
        assert client.post(f"/api/v1/schedules/{schedule['id']}/post").status_code == 404


class TestNoPhantomRows:
    def test_a_schedule_moves_no_money_until_posted(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "kate@example.com")
        before = _balance(client, account)

        _make_schedule(client, account_id=account, category_id=category)

        assert _balance(client, account) == before
        assert client.get("/api/v1/transactions").json()["data"] == []

    def test_upcoming_lists_computed_occurrences(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "leo@example.com")
        _make_schedule(client, account_id=account, category_id=category)

        report = client.get("/api/v1/schedules/upcoming?until=2026-04-30").json()
        dates = [o["date"] for o in report["occurrences"]]

        assert dates == ["2026-01-01", "2026-02-01", "2026-03-01", "2026-04-01"]
        assert all(o["is_posted"] is False for o in report["occurrences"])
        # Still nothing in the ledger.
        assert client.get("/api/v1/transactions").json()["data"] == []

    def test_upcoming_projects_the_balance_impact(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "mia@example.com")
        _make_schedule(client, account_id=account, category_id=category)

        report = client.get("/api/v1/schedules/upcoming?until=2026-03-31").json()

        assert report["total_expense"] == -255000  # three months of rent
        impact = next(i for i in report["impact"] if i["account_id"] == account)
        assert impact["current_balance"] == 500000
        assert impact["projected_balance"] == 500000 - 255000

    def test_past_due_occurrences_are_flagged_overdue(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "nina@example.com")
        _make_schedule(client, account_id=account, category_id=category)

        report = client.get("/api/v1/schedules/upcoming?until=2026-01-31").json()

        assert report["occurrences"][0]["date"] == "2026-01-01"
        assert report["occurrences"][0]["is_overdue"] is True

    def test_the_horizon_is_bounded(self, client: TestClient, session: Session) -> None:
        _setup(client, session, "omar@example.com")
        far = (today() + timedelta(days=900)).isoformat()

        assert client.get(f"/api/v1/schedules/upcoming?until={far}").status_code == 422


class TestPosting:
    def test_posting_creates_a_real_transaction_and_advances(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "paul@example.com")
        schedule = _make_schedule(client, account_id=account, category_id=category)

        response = client.post(f"/api/v1/schedules/{schedule['id']}/post")
        assert response.status_code == 201, response.text
        transaction = response.json()

        assert transaction["date"] == "2026-01-01"
        assert transaction["amount"] == -85000
        assert transaction["category_id"] == category
        assert transaction["scheduled_id"] == schedule["id"]
        assert _balance(client, account) == 500000 - 85000

        after = client.get(f"/api/v1/schedules/{schedule['id']}").json()
        assert after["last_run_date"] == "2026-01-01"
        assert after["next_due_date"] == "2026-02-01"

    def test_an_occurrence_posts_at_most_once(
        self, client: TestClient, session: Session
    ) -> None:
        """The guarantee. A double-click must not bill the user twice."""
        account, category = _setup(client, session, "quinn@example.com")
        schedule = _make_schedule(client, account_id=account, category_id=category)

        assert client.post(f"/api/v1/schedules/{schedule['id']}/post").status_code == 201
        again = client.post(
            f"/api/v1/schedules/{schedule['id']}/post", json={"date": "2026-01-01"}
        )

        assert again.status_code == 409
        assert again.json()["error"]["code"] == "CONFLICT"
        assert _balance(client, account) == 500000 - 85000
        assert len(client.get("/api/v1/transactions").json()["data"]) == 1

    def test_a_date_the_rule_never_produces_is_rejected(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "rosa@example.com")
        schedule = _make_schedule(client, account_id=account, category_id=category)

        response = client.post(
            f"/api/v1/schedules/{schedule['id']}/post", json={"date": "2026-01-17"}
        )
        assert response.status_code == 422

    def test_a_paused_schedule_cannot_post(self, client: TestClient, session: Session) -> None:
        account, category = _setup(client, session, "sam@example.com")
        schedule = _make_schedule(client, account_id=account, category_id=category)
        client.patch(f"/api/v1/schedules/{schedule['id']}", json={"is_active": False})

        assert client.post(f"/api/v1/schedules/{schedule['id']}/post").status_code == 422

    def test_a_posted_occurrence_is_an_ordinary_transaction(
        self, client: TestClient, session: Session
    ) -> None:
        """It can be edited, re-categorised and deleted like any other row —
        and it carries a fingerprint, so a later bank import can match it."""
        account, category = _setup(client, session, "tara@example.com")
        schedule = _make_schedule(client, account_id=account, category_id=category)
        posted = client.post(f"/api/v1/schedules/{schedule['id']}/post").json()

        edited = client.patch(
            f"/api/v1/transactions/{posted['id']}", json={"note": "payé en retard"}
        )
        assert edited.status_code == 200
        assert client.delete(f"/api/v1/transactions/{posted['id']}").status_code == 204
        assert _balance(client, account) == 500000

    def test_an_exhausted_schedule_has_nothing_left_to_post(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "ugo@example.com")
        schedule = _make_schedule(
            client,
            account_id=account,
            category_id=category,
            rrule="RRULE:FREQ=MONTHLY;BYMONTHDAY=1;COUNT=1",
        )

        assert client.post(f"/api/v1/schedules/{schedule['id']}/post").status_code == 201
        exhausted = client.get(f"/api/v1/schedules/{schedule['id']}").json()
        assert exhausted["next_due_date"] is None

        assert client.post(f"/api/v1/schedules/{schedule['id']}/post").status_code == 422


class TestAutoPost:
    def test_auto_post_off_posts_nothing(self, client: TestClient, session: Session) -> None:
        account, category = _setup(client, session, "vera@example.com")
        _make_schedule(client, account_id=account, category_id=category)

        assert _sweep(session) == []
        assert _balance(client, account) == 500000

    def test_auto_post_catches_up_on_every_missed_occurrence(
        self, client: TestClient, session: Session
    ) -> None:
        """Safe to miss a day: a schedule started in the past posts each of its
        due occurrences, once."""
        account, category = _setup(client, session, "wes@example.com")
        start = today().replace(day=1) - timedelta(days=90)
        schedule = _make_schedule(
            client,
            account_id=account,
            category_id=category,
            amount=-10000,
            dtstart=start.isoformat(),
            rrule="RRULE:FREQ=MONTHLY;BYMONTHDAY=1",
            auto_post=True,
        )

        posted = _sweep(session)
        assert len(posted) >= 3
        assert all(t["scheduled_id"] == schedule["id"] for t in posted)
        assert _balance(client, account) == 500000 - 10000 * len(posted)

        # And it is idempotent: a second sweep finds nothing left to do.
        assert _sweep(session) == []
        assert _balance(client, account) == 500000 - 10000 * len(posted)

    def test_auto_post_never_runs_ahead_of_today(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "xena@example.com")
        future = today() + timedelta(days=40)
        _make_schedule(
            client,
            account_id=account,
            category_id=category,
            dtstart=future.isoformat(),
            auto_post=True,
        )

        assert _sweep(session) == []
        assert _balance(client, account) == 500000

    def test_auto_post_and_manual_post_share_one_guarantee(
        self, client: TestClient, session: Session
    ) -> None:
        """Confirming by hand and then sweeping must not double-post."""
        account, category = _setup(client, session, "yann@example.com")
        due = today().replace(day=1)
        schedule = _make_schedule(
            client,
            account_id=account,
            category_id=category,
            amount=-10000,
            dtstart=due.isoformat(),
            rrule="RRULE:FREQ=MONTHLY;BYMONTHDAY=1;COUNT=1",
            auto_post=True,
        )

        assert client.post(f"/api/v1/schedules/{schedule['id']}/post").status_code == 201
        assert _sweep(session) == []
        assert _balance(client, account) == 500000 - 10000


class TestBudgetInteraction:
    def test_a_posted_occurrence_hits_its_envelope_and_conserves(
        self, client: TestClient, session: Session
    ) -> None:
        """A recurring bill is ordinary budget activity — the conservation
        identity must still hold after it posts."""
        account, category = _setup(client, session, "zoe@example.com")
        schedule = _make_schedule(
            client, account_id=account, category_id=category, dtstart="2026-03-01"
        )
        assert (
            client.put(
                f"/api/v1/budget/2026-03/categories/{category}", json={"assigned_amount": 90000}
            ).status_code
            == 200
        )

        client.post(f"/api/v1/schedules/{schedule['id']}/post")

        budget = client.get("/api/v1/budget/2026-03").json()
        row = next(c for c in budget["categories"] if c["category_id"] == category)
        assert row["activity"] == -85000
        assert row["available"] == 5000

        balance = _balance(client, account)
        total_available = sum(c["available"] for c in budget["categories"])
        assert budget["ready_to_assign"] + total_available == balance


def test_scheduled_transactions_are_included_in_the_export(
    client: TestClient, session: Session
) -> None:
    account, category = _setup(client, session, "adam@example.com")
    schedule = _make_schedule(client, account_id=account, category_id=category)

    export = client.get("/api/v1/export?format=json").json()
    assert [s["id"] for s in export["scheduled_transactions"]] == [schedule["id"]]
    assert export["scheduled_transactions"][0]["rrule"] == MONTHLY_1ST


def test_schedules_require_authentication(raw_client: TestClient) -> None:
    assert raw_client.get("/api/v1/schedules").status_code == 401
    assert raw_client.get("/api/v1/schedules/upcoming").status_code == 401


class TestSkipping:
    """REC-6 — one occurrence set aside, typically because the bank import
    already brought that month's bill in."""

    def _monthly(self, client: TestClient, account: str, category: str, **overrides) -> dict:
        return _make_schedule(
            client,
            account_id=account,
            category_id=category,
            amount=-10000,
            dtstart=today().replace(day=1).isoformat(),
            **overrides,
        )

    def _upcoming(self, client: TestClient, schedule_id: str) -> list[dict]:
        body = client.get("/api/v1/schedules/upcoming").json()
        return [o for o in body["occurrences"] if o["schedule_id"] == schedule_id]

    def test_skipping_the_due_occurrence_moves_on_and_stops_counting_it(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "skip1@example.com")
        schedule = self._monthly(client, account, category)
        due = schedule["next_due_date"]

        response = client.post(f"/api/v1/schedules/{schedule['id']}/skips", json={"date": due})
        assert response.status_code == 200, response.text
        assert response.json()["next_due_date"] > due

        # Still listed through its month, flagged, so it can be undone…
        this_month = [o for o in self._upcoming(client, schedule["id"]) if o["date"] == due]
        assert this_month == [this_month[0]] and this_month[0]["is_skipped"] is True
        # …but no longer projected: nothing pending is left inside the horizon
        # except later occurrences.
        upcoming = client.get("/api/v1/schedules/upcoming").json()
        pending = [o for o in upcoming["occurrences"] if not o["is_skipped"] and not o["is_posted"]]
        assert upcoming["total_expense"] == sum(o["amount"] for o in pending)
        assert _balance(client, account) == 500000

    def test_auto_post_leaves_a_skipped_occurrence_alone(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "skip2@example.com")
        start = today().replace(day=1) - timedelta(days=62)
        schedule = _make_schedule(
            client,
            account_id=account,
            category_id=category,
            amount=-10000,
            dtstart=start.replace(day=1).isoformat(),
            auto_post=True,
        )
        # The second of three due months came in by import instead.
        skipped = (start.replace(day=1) + timedelta(days=32)).replace(day=1).isoformat()
        assert (
            client.post(
                f"/api/v1/schedules/{schedule['id']}/skips", json={"date": skipped}
            ).status_code
            == 200
        )

        posted = _sweep(session)
        assert skipped not in {t["date"] for t in posted}
        assert len(posted) >= 2
        assert _balance(client, account) == 500000 - 10000 * len(posted)
        assert _sweep(session) == []

    def test_restoring_makes_it_due_again(self, client: TestClient, session: Session) -> None:
        account, category = _setup(client, session, "skip3@example.com")
        schedule = self._monthly(client, account, category)
        due = schedule["next_due_date"]
        client.post(f"/api/v1/schedules/{schedule['id']}/skips", json={"date": due})

        response = client.delete(f"/api/v1/schedules/{schedule['id']}/skips/{due}")
        assert response.status_code == 200
        assert response.json()["next_due_date"] == due
        listed = [o for o in self._upcoming(client, schedule["id"]) if o["date"] == due]
        assert listed[0]["is_skipped"] is False
        # Idempotent: restoring again changes nothing.
        assert client.delete(f"/api/v1/schedules/{schedule['id']}/skips/{due}").status_code == 200

    def test_posted_skipped_and_invented_dates_are_refused(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "skip4@example.com")
        schedule = self._monthly(client, account, category)
        sid = schedule["id"]
        first = schedule["next_due_date"]

        assert client.post(f"/api/v1/schedules/{sid}/post", json={"date": first}).status_code == 201
        # Already in the ledger: delete the transaction, don't skip it.
        assert (
            client.post(f"/api/v1/schedules/{sid}/skips", json={"date": first}).status_code == 422
        )

        second = client.get(f"/api/v1/schedules/{sid}").json()["next_due_date"]
        assert (
            client.post(f"/api/v1/schedules/{sid}/skips", json={"date": second}).status_code == 200
        )
        # Skipping twice is the same skip.
        assert (
            client.post(f"/api/v1/schedules/{sid}/skips", json={"date": second}).status_code == 200
        )
        # A skipped occurrence never posts.
        assert (
            client.post(f"/api/v1/schedules/{sid}/post", json={"date": second}).status_code == 422
        )

        not_an_occurrence = (today().replace(day=1) + timedelta(days=1)).isoformat()
        response = client.post(f"/api/v1/schedules/{sid}/skips", json={"date": not_an_occurrence})
        assert response.status_code == 422

    def test_skips_are_scoped_to_the_user(self, client: TestClient, session: Session) -> None:
        account, category = _setup(client, session, "skip5@example.com")
        schedule = self._monthly(client, account, category)

        _login_fresh_user(client, session, "skip6@example.com")
        response = client.post(
            f"/api/v1/schedules/{schedule['id']}/skips", json={"date": schedule["next_due_date"]}
        )
        assert response.status_code == 404
