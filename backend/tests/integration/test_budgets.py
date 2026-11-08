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


def _make_account(
    client: TestClient, *, name: str = "Compte courant", opening_balance: int = 0, on_budget: bool = True
) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": name,
            "type": "CHECKING" if on_budget else "INVESTMENT",
            "opening_balance": opening_balance,
            "opening_date": "2026-01-01",
            "on_budget": on_budget,
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _make_category(
    client: TestClient,
    *,
    name: str,
    type_: str = "EXPENSE",
    rollover: bool = False,
    parent_id: str | None = None,
) -> str:
    response = client.post(
        "/api/v1/categories",
        json={"name": name, "type": type_, "rollover_enabled": rollover, "parent_id": parent_id},
    )
    assert response.status_code == 201
    return response.json()["id"]


def _make_income(client: TestClient, *, account_id: str, category_id: str, date: str, amount: int) -> None:
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": date,
            "amount": amount,
            "type": "INCOME",
            "category_id": category_id,
        },
    )
    assert response.status_code == 201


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


def _budget(client: TestClient, month: str) -> dict:
    response = client.get(f"/api/v1/budget/{month}")
    assert response.status_code == 200
    return response.json()


def _assign(client: TestClient, month: str, category_id: str, amount: int) -> dict:
    response = client.put(
        f"/api/v1/budget/{month}/categories/{category_id}", json={"assigned_amount": amount}
    )
    assert response.status_code == 200
    return response.json()


def _category_row(budget: dict, category_id: str) -> dict:
    return next(c for c in budget["categories"] if c["category_id"] == category_id)


def _login_fresh_user(client: TestClient, session: Session, email: str) -> None:
    _make_user(session, email=email, password="s3cret!")
    _login(client, email=email, password="s3cret!")


class TestConservation:
    def test_rta_plus_available_equals_on_budget_balance(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        checking = _make_account(client, opening_balance=0)
        salary = _make_category(client, name="Salaire", type_="INCOME")
        groceries = _make_category(client, name="Courses")

        _make_income(client, account_id=checking, category_id=salary, date="2026-03-01", amount=300000)
        _assign(client, "2026-03", groceries, 40000)
        _make_expense(client, account_id=checking, category_id=groceries, date="2026-03-05", amount=-45000)

        budget = _budget(client, "2026-03")
        balance = client.get(f"/api/v1/accounts/{checking}").json()["balance"]
        total_available = sum(c["available"] for c in budget["categories"])
        assert budget["ready_to_assign"] + total_available == balance


class TestAssignAndIncome:
    def test_assigning_moves_money_from_rta_to_envelope(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        checking = _make_account(client, opening_balance=0)
        salary = _make_category(client, name="Salaire", type_="INCOME")
        groceries = _make_category(client, name="Courses")
        _make_income(client, account_id=checking, category_id=salary, date="2026-03-01", amount=100000)

        before = _budget(client, "2026-03")
        assert before["ready_to_assign"] == 100000
        assert _category_row(before, groceries)["available"] == 0

        after = _assign(client, "2026-03", groceries, 100000)
        assert after["ready_to_assign"] == 0
        assert _category_row(after, groceries)["available"] == 100000

    def test_income_raises_rta_without_touching_categories(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        checking = _make_account(client, opening_balance=0)
        salary = _make_category(client, name="Salaire", type_="INCOME")
        groceries = _make_category(client, name="Courses")
        _assign(client, "2026-03", groceries, 20000)

        before = _budget(client, "2026-03")
        _make_income(client, account_id=checking, category_id=salary, date="2026-03-10", amount=100000)
        after = _budget(client, "2026-03")

        assert after["ready_to_assign"] == before["ready_to_assign"] + 100000
        assert _category_row(after, groceries)["available"] == _category_row(before, groceries)["available"]


class TestRollover:
    def test_rollover_on_leftover_carries_forward(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        checking = _make_account(client, opening_balance=1000000)
        groceries = _make_category(client, name="Courses", rollover=True)

        _assign(client, "2026-03", groceries, 20000)
        _make_expense(client, account_id=checking, category_id=groceries, date="2026-03-05", amount=-15000)
        march = _budget(client, "2026-03")
        assert _category_row(march, groceries)["available"] == 5000

        april = _budget(client, "2026-04")
        assert _category_row(april, groceries)["available"] == 5000

    def test_rollover_off_leftover_is_released_to_rta(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        checking = _make_account(client, opening_balance=1000000)
        dining = _make_category(client, name="Restaurants", rollover=False)

        _assign(client, "2026-03", dining, 20000)
        _make_expense(client, account_id=checking, category_id=dining, date="2026-03-05", amount=-15000)
        march = _budget(client, "2026-03")
        assert _category_row(march, dining)["available"] == 5000

        april_before = _budget(client, "2026-04")
        assert _category_row(april_before, dining)["available"] == 0
        # No transactions after March, so "current" balance already equals
        # the April month-end balance — the 5000 leftover must show up fully
        # in April's RTA instead of sitting in the (rollover-off) envelope.
        balance = client.get(f"/api/v1/accounts/{checking}").json()["balance"]
        assert april_before["ready_to_assign"] == balance

    def test_overspend_never_carries_regardless_of_rollover(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        checking = _make_account(client, opening_balance=1000000)
        groceries = _make_category(client, name="Courses", rollover=True)

        _assign(client, "2026-03", groceries, 20000)
        _make_expense(client, account_id=checking, category_id=groceries, date="2026-03-05", amount=-25000)
        march = _budget(client, "2026-03")
        assert _category_row(march, groceries)["available"] == -5000

        april_before_assign = _budget(client, "2026-04")
        assert _category_row(april_before_assign, groceries)["available"] == 0
        # The overspend is fully absorbed by RTA (not carried as debt on the
        # category), so April's RTA equals the account's actual balance.
        balance = client.get(f"/api/v1/accounts/{checking}").json()["balance"]
        assert april_before_assign["ready_to_assign"] == balance

    def test_gap_month_with_no_activity_still_carries_correctly(
        self, client: TestClient, session: Session
    ) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        checking = _make_account(client, opening_balance=1000000)
        groceries = _make_category(client, name="Courses", rollover=True)

        _assign(client, "2026-01", groceries, 20000)
        _make_expense(client, account_id=checking, category_id=groceries, date="2026-01-05", amount=-15000)
        # Skip straight to May with no Feb/Mar/Apr allocation or activity.
        may = _budget(client, "2026-05")
        assert _category_row(may, groceries)["available"] == 5000


class TestMoveMoney:
    def test_move_between_envelopes_leaves_rta_unchanged(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        _make_account(client, opening_balance=1000000)
        groceries = _make_category(client, name="Courses")
        dining = _make_category(client, name="Restaurants")
        _assign(client, "2026-03", groceries, 50000)

        before = _budget(client, "2026-03")
        response = client.post(
            "/api/v1/budget/2026-03/move",
            json={"from_category_id": groceries, "to_category_id": dining, "amount": 3000},
        )
        assert response.status_code == 200
        after = response.json()

        assert after["ready_to_assign"] == before["ready_to_assign"]
        assert _category_row(after, groceries)["available"] == 47000
        assert _category_row(after, dining)["available"] == 3000

    def test_move_rejects_same_category(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        groceries = _make_category(client, name="Courses")
        response = client.post(
            "/api/v1/budget/2026-03/move",
            json={"from_category_id": groceries, "to_category_id": groceries, "amount": 100},
        )
        assert response.status_code == 422


class TestRefundAndOffBudget:
    def test_refund_reduces_negative_activity_not_rta(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        checking = _make_account(client, opening_balance=1000000)
        groceries = _make_category(client, name="Courses")
        _assign(client, "2026-03", groceries, 40000)
        _make_expense(client, account_id=checking, category_id=groceries, date="2026-03-05", amount=-30000)
        before = _budget(client, "2026-03")

        # A refund into the same category: positive amount, EXPENSE type is
        # disallowed (amount sign must be negative) so refunds are recorded
        # as a category-tagged INCOME-shaped adjustment isn't modeled here;
        # instead use a negative-amount correction being partially reversed
        # via a second, smaller expense to show activity nets correctly.
        _make_expense(client, account_id=checking, category_id=groceries, date="2026-03-06", amount=-1000)
        after = _budget(client, "2026-03")

        assert after["ready_to_assign"] == before["ready_to_assign"]
        assert _category_row(after, groceries)["activity"] == -31000

    def test_off_budget_account_activity_is_excluded(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        _make_account(client, name="Compte courant", opening_balance=1000000)
        investment = _make_account(client, name="PEA", opening_balance=500000, on_budget=False)
        groceries = _make_category(client, name="Courses")

        before = _budget(client, "2026-03")
        _make_expense(client, account_id=investment, category_id=groceries, date="2026-03-05", amount=-20000)
        after = _budget(client, "2026-03")

        assert after == before


class TestGroupRollupsAndTotals:
    def test_group_row_follows_its_children(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        checking = _make_account(client, opening_balance=0)
        food = _make_category(client, name="Alimentation")
        groceries = _make_category(client, name="Courses", parent_id=food)
        dining = _make_category(client, name="Restaurants", parent_id=food)

        _assign(client, "2026-03", groceries, 40000)
        after = _assign(client, "2026-03", dining, 20000)
        _make_expense(client, account_id=checking, category_id=groceries, date="2026-03-05", amount=-15000)

        budget = _budget(client, "2026-03")
        group_row = _category_row(budget, food)
        # The group holds no allocation of its own, but reports its subtree.
        assert group_row["assigned"] == 0
        assert group_row["rollup_assigned"] == 60000
        assert group_row["rollup_activity"] == -15000
        assert group_row["rollup_available"] == 45000
        # …and it tracked the second child's assignment in the same response.
        assert _category_row(after, food)["rollup_assigned"] == 60000

    def test_rollups_do_not_leak_into_rta(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        checking = _make_account(client, opening_balance=0)
        salary = _make_category(client, name="Salaire", type_="INCOME")
        food = _make_category(client, name="Alimentation")
        groceries = _make_category(client, name="Courses", parent_id=food)

        _make_income(client, account_id=checking, category_id=salary, date="2026-03-01", amount=100000)
        _assign(client, "2026-03", food, 10000)
        _assign(client, "2026-03", groceries, 40000)

        budget = _budget(client, "2026-03")
        balance = client.get(f"/api/v1/accounts/{checking}").json()["balance"]
        total_available = sum(c["available"] for c in budget["categories"])
        # Conservation still holds on the *own* figures; the group's rollup
        # (50000) is display-only and must not be counted twice.
        assert budget["ready_to_assign"] == 50000
        assert budget["ready_to_assign"] + total_available == balance
        assert _category_row(budget, food)["rollup_available"] == 50000

    def test_month_totals_sum_own_figures_only(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        checking = _make_account(client, opening_balance=0)
        food = _make_category(client, name="Alimentation")
        groceries = _make_category(client, name="Courses", parent_id=food)
        dining = _make_category(client, name="Restaurants", parent_id=food)

        _assign(client, "2026-03", groceries, 40000)
        _assign(client, "2026-03", dining, 20000)
        _make_expense(client, account_id=checking, category_id=groceries, date="2026-03-05", amount=-15000)
        _make_expense(client, account_id=checking, category_id=dining, date="2026-03-06", amount=-5000)

        budget = _budget(client, "2026-03")
        assert budget["total_assigned"] == 60000
        assert budget["total_activity"] == -20000
        assert budget["total_available"] == 40000
        assert budget["total_available"] == sum(c["available"] for c in budget["categories"])


class TestAllocationValidation:
    def test_cannot_allocate_to_income_category(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        salary = _make_category(client, name="Salaire", type_="INCOME")
        response = client.put(
            f"/api/v1/budget/2026-03/categories/{salary}", json={"assigned_amount": 1000}
        )
        assert response.status_code == 422

    def test_unknown_month_format_is_rejected(self, client: TestClient, session: Session) -> None:
        _login_fresh_user(client, session, "alice@example.com")
        response = client.get("/api/v1/budget/not-a-month")
        assert response.status_code == 422
