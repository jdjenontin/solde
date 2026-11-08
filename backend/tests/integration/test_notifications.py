"""NOTIF-1 — notifications composed from the existing reads: idempotent,
dismissals permanent, preferences respected, and the insight card's "Ignorer"
hiding the same signal in both places."""

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User
from app.services.schedules import today


def _login(client: TestClient, session: Session, email: str) -> None:
    session.add(User(email=email, password_hash=hash_password("s3cret!")))
    session.commit()
    client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"})


def _account(client: TestClient) -> str:
    return client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte",
            "type": "CHECKING",
            "opening_balance": 500000,
            "opening_date": "2020-01-01",
        },
    ).json()["id"]


def _category(client: TestClient, name: str) -> str:
    return client.post("/api/v1/categories", json={"name": name, "type": "EXPENSE"}).json()["id"]


def _bill_due_today(client: TestClient, account: str, category: str, *, auto_post: bool = False):
    response = client.post(
        "/api/v1/schedules",
        json={
            "account_id": account,
            "category_id": category,
            "amount": -85000,
            "type": "EXPENSE",
            "rrule": "RRULE:FREQ=MONTHLY",
            "dtstart": today().isoformat(),
            "description": "Loyer",
            "auto_post": auto_post,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _notifications(client: TestClient, **params) -> dict:
    response = client.get("/api/v1/notifications", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _of_kind(body: dict, kind: str) -> list[dict]:
    return [n for n in body["notifications"] if n["kind"] == kind]


def test_a_due_bill_is_notified_once_however_often_it_refreshes(
    client: TestClient, session: Session
) -> None:
    _login(client, session, "bills@example.com")
    schedule = _bill_due_today(client, _account(client), _category(client, "Loyer"))

    first = _notifications(client)
    second = _notifications(client)

    (bill,) = _of_kind(first, "BILL_DUE")
    assert bill["payload"]["schedule_id"] == schedule["id"]
    assert bill["payload"]["amount"] == -85000  # the report's figure, not a copy
    assert _of_kind(second, "BILL_DUE") == [bill]
    assert first["unread_count"] == second["unread_count"] >= 1


def test_auto_posted_bills_need_no_attention(client: TestClient, session: Session) -> None:
    _login(client, session, "auto@example.com")
    _bill_due_today(client, _account(client), _category(client, "Loyer"), auto_post=True)
    assert _of_kind(_notifications(client), "BILL_DUE") == []


def test_read_marks_and_unread_filter(client: TestClient, session: Session) -> None:
    _login(client, session, "reader@example.com")
    _bill_due_today(client, _account(client), _category(client, "Loyer"))
    (bill,) = _of_kind(_notifications(client), "BILL_DUE")

    assert client.post(f"/api/v1/notifications/{bill['id']}/read").status_code == 204
    body = _notifications(client, unread=True)
    assert bill["id"] not in {n["id"] for n in body["notifications"]}

    assert client.post("/api/v1/notifications/read-all").status_code == 204
    assert _notifications(client)["unread_count"] == 0


def test_a_dismissal_is_never_regenerated(client: TestClient, session: Session) -> None:
    _login(client, session, "dismiss@example.com")
    _bill_due_today(client, _account(client), _category(client, "Loyer"))
    (bill,) = _of_kind(_notifications(client), "BILL_DUE")

    assert client.post(f"/api/v1/notifications/{bill['id']}/dismiss").status_code == 204
    assert _of_kind(_notifications(client), "BILL_DUE") == []


def test_preferences_switch_kinds_off(client: TestClient, session: Session) -> None:
    _login(client, session, "prefs@example.com")
    assert client.get("/api/v1/notifications/preferences").json() == {
        "disabled_kinds": [],
        "bill_due_days": 3,
    }
    saved = client.put(
        "/api/v1/notifications/preferences",
        json={"disabled_kinds": ["BILL_DUE"], "bill_due_days": 7},
    )
    assert saved.status_code == 200
    _bill_due_today(client, _account(client), _category(client, "Loyer"))
    assert _of_kind(_notifications(client), "BILL_DUE") == []
    assert client.get("/api/v1/notifications/preferences").json()["bill_due_days"] == 7


def test_ignoring_an_insight_hides_it_in_the_feed_and_the_bell(
    client: TestClient, session: Session
) -> None:
    _login(client, session, "insight@example.com")
    account, courses = _account(client), _category(client, "Courses")
    month = today().strftime("%Y-%m")
    client.put(f"/api/v1/budget/{month}/categories/{courses}", json={"assigned_amount": 10000})
    client.post(
        "/api/v1/transactions",
        json={
            "account_id": account,
            "date": today().isoformat(),
            "amount": -25000,
            "type": "EXPENSE",
            "category_id": courses,
        },
    )
    feed = client.get("/api/v1/reports/insights").json()["insights"]
    (overspent,) = [i for i in feed if i["kind"] == "OVERSPENT"]
    assert _of_kind(_notifications(client), "OVERSPENT")

    dismissed = client.post(f"/api/v1/reports/insights/{overspent['id']}/dismiss")
    assert dismissed.status_code == 204
    assert overspent["id"] not in {
        i["id"] for i in client.get("/api/v1/reports/insights").json()["insights"]
    }
    assert _of_kind(_notifications(client), "OVERSPENT") == []
    assert client.post("/api/v1/reports/insights/nope/dismiss").status_code == 404


def test_notifications_are_per_user(client: TestClient, session: Session) -> None:
    _login(client, session, "owner@example.com")
    _bill_due_today(client, _account(client), _category(client, "Loyer"))
    (bill,) = _of_kind(_notifications(client), "BILL_DUE")

    _login(client, session, "other@example.com")
    assert _notifications(client)["notifications"] == []
    assert client.post(f"/api/v1/notifications/{bill['id']}/read").status_code == 404
