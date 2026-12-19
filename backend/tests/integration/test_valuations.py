"""ACC-7 — account valuations and the balance rule they change.

A valuation is a fact, not a stored balance: with the latest valuation V
dated ≤ t, `balance(t) = V.value + Σ amount where V.date < date ≤ t`; without
one, the plain ledger. Off-budget only, so the conservation identity's inputs
stay `opening + Σ`.
"""

from datetime import date, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.clock import today
from app.core.security import hash_password
from app.models.account import Account
from app.models.user import User
from app.models.valuation import AccountValuation
from app.services import accounts as accounts_service


def _login_fresh_user(client: TestClient, session: Session, email: str) -> None:
    user = User(email=email, password_hash=hash_password("s3cret!"))
    session.add(user)
    session.commit()
    assert (
        client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"}).status_code
        == 200
    )


def _account(
    client: TestClient,
    *,
    name: str = "PEA",
    type_: str = "INVESTMENT",
    opening_balance: int = 100_000,
    on_budget: bool = False,
    is_liability: bool = False,
) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": name,
            "type": type_,
            "opening_balance": opening_balance,
            "opening_date": "2026-01-01",
            "on_budget": on_budget,
            "is_liability": is_liability,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _income(client: TestClient, account: str, *, date: str, amount: int, status="CLEARED") -> None:
    category = client.post(
        "/api/v1/categories", json={"name": f"Revenu {date}", "type": "INCOME"}
    ).json()["id"]
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account,
            "date": date,
            "amount": amount,
            "type": "INCOME",
            "category_id": category,
            "status": status,
        },
    )
    assert response.status_code == 201, response.text


def _value(client: TestClient, account: str, *, date: str, value: int):
    return client.post(
        f"/api/v1/accounts/{account}/valuations", json={"date": date, "value": value}
    )


def _balance(client: TestClient, account: str) -> dict:
    read = client.get(f"/api/v1/accounts/{account}").json()
    return {k: read[k] for k in ("balance", "cleared_balance", "reconciled_balance")}


def _balance_as_of(session: Session, account: str, as_of: str) -> int:
    """The balance rule at a past date — what reconciliation and the budget
    read — straight from the service, which no endpoint exposes on its own."""
    row = session.get(Account, UUID(account))
    user = session.get(User, row.user_id)
    return accounts_service.balance_of(session, user, row.id, as_of=date.fromisoformat(as_of))[
        "balance"
    ]


def test_balance_with_zero_one_and_many_valuations(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "alice@example.com")
    pea = _account(client)
    _income(client, pea, date="2026-02-10", amount=10_000)
    _income(client, pea, date="2026-03-10", amount=5_000, status="PENDING")
    _income(client, pea, date="2026-04-10", amount=2_000)

    # 0 valuations: the plain ledger.
    assert _balance(client, pea)["balance"] == 117_000

    # 1 valuation on 31/03: 31/03 supersedes everything before it, the April
    # row is added on top. `cleared_balance` sums only cleared rows after it.
    assert _value(client, pea, date="2026-03-31", value=150_000).status_code == 201
    assert _balance(client, pea) == {
        "balance": 152_000,
        "cleared_balance": 152_000,
        "reconciled_balance": 150_000,
    }
    # As of a date before the valuation, it doesn't apply yet.
    assert _balance_as_of(session, pea, "2026-02-28") == 110_000
    # As of the valuation's own date, the valuation *is* the balance.
    assert _balance_as_of(session, pea, "2026-03-31") == 150_000

    # N valuations: the latest ≤ t wins.
    assert _value(client, pea, date="2026-04-30", value=160_000).status_code == 201
    assert _balance(client, pea)["balance"] == 160_000
    assert _balance_as_of(session, pea, "2026-04-15") == 152_000

    read = client.get(f"/api/v1/accounts/{pea}").json()
    assert read["balance"] == 160_000
    assert read["latest_valuation_date"] is not None
    assert read["latest_valuation_date"] == "2026-04-30"


def test_valuation_is_refused_on_an_on_budget_account(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "bob@example.com")
    checking = _account(client, name="Courant", type_="CHECKING", on_budget=True)

    response = _value(client, checking, date="2026-03-31", value=1)

    assert response.status_code == 422
    assert response.json()["error"]["details"]["field"] == "account_id"


def test_sign_must_follow_the_account(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "carol@example.com")
    pea = _account(client)
    loan = _account(client, name="Prêt", type_="LOAN", opening_balance=-150_000, is_liability=True)

    assert _value(client, pea, date="2026-03-31", value=-1).status_code == 422
    assert _value(client, loan, date="2026-03-31", value=1).status_code == 422
    assert _value(client, loan, date="2026-03-31", value=-148_000).status_code == 201
    assert _balance(client, loan)["balance"] == -148_000


def test_upsert_on_date_and_delete_falls_back(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "dave@example.com")
    pea = _account(client)
    _income(client, pea, date="2026-02-10", amount=10_000)

    first = _value(client, pea, date="2026-03-31", value=150_000).json()
    again = _value(client, pea, date="2026-03-31", value=151_000).json()
    assert again["id"] == first["id"]
    assert again["value"] == 151_000
    later = _value(client, pea, date="2026-04-30", value=160_000).json()
    assert len(client.get(f"/api/v1/accounts/{pea}/valuations").json()) == 2

    assert client.delete(f"/api/v1/accounts/{pea}/valuations/{later['id']}").status_code == 204
    assert _balance(client, pea)["balance"] == 151_000  # previous valuation
    assert client.delete(f"/api/v1/accounts/{pea}/valuations/{first['id']}").status_code == 204
    assert _balance(client, pea)["balance"] == 110_000  # the ledger
    assert client.get(f"/api/v1/accounts/{pea}").json()["latest_valuation_date"] is None


def test_net_worth_point_picks_the_valuation_at_or_before_its_cutoff(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "erin@example.com")
    checking = _account(client, name="Courant", type_="CHECKING", on_budget=True)
    pea = _account(client)
    _income(client, checking, date="2026-02-05", amount=20_000)
    _income(client, pea, date="2026-02-10", amount=10_000)
    _income(client, pea, date="2026-03-15", amount=3_000)  # before the valuation: superseded
    _income(client, pea, date="2026-04-10", amount=2_000)  # after: added on top
    _value(client, pea, date="2026-03-20", value=150_000)

    points = client.get("/api/v1/reports/net-worth", params={"from": "2026-01", "to": "2026-04"}).json()[
        "points"
    ]
    by_period = {p["period"]: p for p in points}

    assert by_period["2026-01"]["net_worth"] == 200_000
    assert by_period["2026-02"]["net_worth"] == 120_000 + 110_000
    assert by_period["2026-03"]["net_worth"] == 120_000 + 150_000
    assert by_period["2026-04"]["net_worth"] == 120_000 + 152_000

    # `GET /accounts` totals equal the last net-worth point.
    accounts = client.get("/api/v1/accounts").json()
    assert sum(a["balance"] for a in accounts) == by_period["2026-04"]["net_worth"]


def test_conservation_identity_is_untouched_by_valuations(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "frank@example.com")
    checking = _account(client, name="Courant", type_="CHECKING", on_budget=True)
    pea = _account(client)
    _income(client, checking, date="2026-03-05", amount=20_000)
    _value(client, pea, date="2026-03-31", value=999_999)

    budget = client.get("/api/v1/budget/2026-03").json()
    on_budget = sum(a["balance"] for a in client.get("/api/v1/accounts").json() if a["on_budget"])

    assert on_budget == 120_000
    assert (
        budget["ready_to_assign"] + sum(c["available"] for c in budget["categories"]) == on_budget
    )


def test_valuations_are_scoped_to_the_user(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "grace@example.com")
    pea = _account(client)
    vid = _value(client, pea, date="2026-03-31", value=1).json()["id"]
    client.post("/api/v1/auth/logout")
    _login_fresh_user(client, session, "heidi@example.com")

    assert client.get(f"/api/v1/accounts/{pea}/valuations").status_code == 404
    assert _value(client, pea, date="2026-04-30", value=1).status_code == 404
    assert client.delete(f"/api/v1/accounts/{pea}/valuations/{vid}").status_code == 404


def test_a_future_valuation_is_refused(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "ivan@example.com")
    pea = _account(client)

    response = _value(client, pea, date=(today() + timedelta(days=1)).isoformat(), value=1)

    assert response.status_code == 422
    assert response.json()["error"]["details"]["field"] == "date"
    assert _value(client, pea, date=today().isoformat(), value=1).status_code == 201


def test_a_stored_future_valuation_does_not_move_any_balance(
    client: TestClient, session: Session
) -> None:
    """Rows recorded before future dates were refused: listed, so they can be
    deleted, but no balance starts from them until their day comes."""
    _login_fresh_user(client, session, "judy@example.com")
    pea = _account(client)
    now = today()
    later = now + timedelta(days=11)
    _value(client, pea, date=now.isoformat(), value=53_239)
    # Already entered, dated after the stray valuation.
    _income(client, pea, date=(later + timedelta(days=1)).isoformat(), amount=1_000)
    row = session.get(Account, UUID(pea))
    session.add(AccountValuation(user_id=row.user_id, account_id=row.id, date=later, value=9_606))
    session.commit()

    read = client.get(f"/api/v1/accounts/{pea}").json()
    assert read["balance"] == 54_239
    assert read["latest_valuation_date"] == now.isoformat()

    register = client.get("/api/v1/transactions", params={"account_id": pea}).json()
    assert register["data"][0]["running_balance"] == 54_239

    # The month-end point that covers both the stray valuation and the entry.
    month = (later + timedelta(days=1)).strftime("%Y-%m")
    points = client.get("/api/v1/reports/net-worth", params={"from": month, "to": month}).json()[
        "points"
    ]
    assert points[-1]["net_worth"] == 54_239

    assert len(client.get(f"/api/v1/accounts/{pea}/valuations").json()) == 2
