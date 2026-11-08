from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User


def _make_user(session: Session, *, email: str, password: str) -> User:
    user = User(email=email, password_hash=hash_password(password))
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _login(client: TestClient, *, email: str, password: str) -> None:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200


def _login_fresh_user(client: TestClient, session: Session, email: str = "alice@example.com") -> None:
    _make_user(session, email=email, password="s3cret!")
    _login(client, email=email, password="s3cret!")


def _make_account(client: TestClient, *, opening_balance: int = 0) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte courant",
            "type": "CHECKING",
            "opening_balance": opening_balance,
            "opening_date": "2026-01-01",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _make_category(client: TestClient, *, name: str, type_: str = "EXPENSE") -> str:
    response = client.post("/api/v1/categories", json={"name": name, "type": type_})
    assert response.status_code == 201
    return response.json()["id"]


def _assign(client: TestClient, month: str, category_id: str, amount: int) -> None:
    response = client.put(
        f"/api/v1/budget/{month}/categories/{category_id}", json={"assigned_amount": amount}
    )
    assert response.status_code == 200


def _make_expense(client: TestClient, *, account_id: str, category_id: str, date: str, amount: int) -> None:
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": date,
            "amount": amount,
            "type": "EXPENSE",
            "category_id": category_id,
        },
    )
    assert response.status_code == 201


class TestCreateGoal:
    def test_creates_a_new_category_when_name_given(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session)
        response = client.post(
            "/api/v1/goals",
            json={"name": "Vacances 2026", "target_amount": 200000, "target_date": "2026-07-01"},
        )
        assert response.status_code == 201
        body = response.json()
        assert body["name"] == "Vacances 2026"
        assert body["target_amount"] == 200000
        assert body["target_date"] == "2026-07-01"
        assert body["status"] == "ACTIVE"
        assert body["progress"] == 0
        assert body["percent"] == 0.0

        categories = client.get("/api/v1/categories").json()
        category = next(c for c in categories if c["id"] == body["category_id"])
        assert category["name"] == "Vacances 2026"
        assert category["type"] == "EXPENSE"
        # A goal only makes sense with rollover on (progress accumulates).
        assert category["rollover_enabled"] is True

    def test_links_an_existing_category(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session)
        category_id = _make_category(client, name="Épargne voiture")
        response = client.post(
            "/api/v1/goals", json={"category_id": category_id, "target_amount": 500000}
        )
        assert response.status_code == 201
        body = response.json()
        assert body["category_id"] == category_id
        assert body["name"] == "Épargne voiture"

        category = client.get("/api/v1/categories").json()
        linked = next(c for c in category if c["id"] == category_id)
        assert linked["rollover_enabled"] is True

    def test_rejects_both_category_id_and_name(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session)
        category_id = _make_category(client, name="Épargne voiture")
        response = client.post(
            "/api/v1/goals",
            json={"category_id": category_id, "name": "Autre nom", "target_amount": 1000},
        )
        assert response.status_code == 400

    def test_rejects_neither_category_id_nor_name(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session)
        response = client.post("/api/v1/goals", json={"target_amount": 1000})
        assert response.status_code == 400

    def test_rejects_income_category(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session)
        category_id = _make_category(client, name="Salaire", type_="INCOME")
        response = client.post(
            "/api/v1/goals", json={"category_id": category_id, "target_amount": 1000}
        )
        assert response.status_code == 422

    def test_rejects_category_already_linked_to_a_goal(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session)
        category_id = _make_category(client, name="Épargne voiture")
        first = client.post(
            "/api/v1/goals", json={"category_id": category_id, "target_amount": 1000}
        )
        assert first.status_code == 201
        second = client.post(
            "/api/v1/goals", json={"category_id": category_id, "target_amount": 2000}
        )
        assert second.status_code == 409

    def test_rejects_archived_category(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session)
        category_id = _make_category(client, name="Épargne voiture")
        archive = client.patch(f"/api/v1/categories/{category_id}", json={"is_archived": True})
        assert archive.status_code == 200
        response = client.post(
            "/api/v1/goals", json={"category_id": category_id, "target_amount": 1000}
        )
        assert response.status_code == 422


class TestProgress:
    def test_progress_tracks_accumulated_available(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session)
        _make_account(client, opening_balance=1000000)
        goal = client.post(
            "/api/v1/goals", json={"name": "Vacances 2026", "target_amount": 100000}
        ).json()

        _assign(client, "2026-03", goal["category_id"], 40000)
        after_assign = client.get(f"/api/v1/goals/{goal['id']}").json()
        assert after_assign["progress"] == 40000
        assert after_assign["percent"] == 40.0

    def test_progress_survives_month_boundary_via_rollover(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session)
        _make_account(client, opening_balance=1000000)
        goal = client.post(
            "/api/v1/goals", json={"name": "Vacances 2026", "target_amount": 100000}
        ).json()
        # Fund it in a past month; today's month has no allocation of its own,
        # but the goal's rollover-enabled category should still show the
        # carried-forward total right now.
        _assign(client, "2020-01", goal["category_id"], 60000)

        current = client.get(f"/api/v1/goals/{goal['id']}").json()
        assert current["progress"] == 60000
        assert current["percent"] == 60.0

    def test_spending_on_the_goal_category_reduces_progress(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session)
        account_id = _make_account(client, opening_balance=1000000)
        goal = client.post(
            "/api/v1/goals", json={"name": "Vacances 2026", "target_amount": 100000}
        ).json()
        _assign(client, "2026-03", goal["category_id"], 50000)
        _make_expense(
            client, account_id=account_id, category_id=goal["category_id"], date="2026-03-05", amount=-20000
        )

        after_spend = client.get(f"/api/v1/goals/{goal['id']}").json()
        assert after_spend["progress"] == 30000


class TestUpdateAndDelete:
    def test_update_target_and_status(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session)
        goal = client.post(
            "/api/v1/goals", json={"name": "Vacances 2026", "target_amount": 100000}
        ).json()

        response = client.patch(
            f"/api/v1/goals/{goal['id']}",
            json={"target_amount": 150000, "target_date": "2027-01-01", "status": "COMPLETED"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["target_amount"] == 150000
        assert body["target_date"] == "2027-01-01"
        assert body["status"] == "COMPLETED"

    def test_delete_removes_goal_but_keeps_category(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session)
        goal = client.post(
            "/api/v1/goals", json={"name": "Vacances 2026", "target_amount": 100000}
        ).json()

        delete_response = client.delete(f"/api/v1/goals/{goal['id']}")
        assert delete_response.status_code == 204
        assert client.get(f"/api/v1/goals/{goal['id']}").status_code == 404

        categories = client.get("/api/v1/categories").json()
        assert any(c["id"] == goal["category_id"] for c in categories)

    def test_list_goals(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session)
        client.post("/api/v1/goals", json={"name": "Vacances 2026", "target_amount": 100000})
        client.post("/api/v1/goals", json={"name": "Voiture", "target_amount": 500000})

        response = client.get("/api/v1/goals")
        assert response.status_code == 200
        names = {g["name"] for g in response.json()}
        assert names == {"Vacances 2026", "Voiture"}
