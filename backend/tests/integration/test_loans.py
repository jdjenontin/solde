"""ACC-8 — `GET/PUT/DELETE /accounts/{id}/loan`: terms stored, projection
derived from the valuation-corrected balance."""

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User


def _login_fresh_user(client: TestClient, session: Session, email: str) -> None:
    user = User(email=email, password_hash=hash_password("s3cret!"))
    session.add(user)
    session.commit()
    assert (
        client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"}).status_code
        == 200
    )


def _loan_account(client: TestClient, *, opening_balance: int = -15_000_000) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Prêt immobilier",
            "type": "LOAN",
            "opening_balance": opening_balance,
            "opening_date": "2026-01-01",
            "on_budget": False,
            "is_liability": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


TERMS = {
    "lender": "Banque Populaire",
    "interest_rate": "4.5",
    "term_months": 240,
    "monthly_payment": 94_899,
    "start_date": "2026-01-05",
}


def test_put_then_get_returns_terms_and_projection(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "alice@example.com")
    loan = _loan_account(client)

    put = client.put(f"/api/v1/accounts/{loan}/loan", json=TERMS)
    assert put.status_code == 200, put.text
    body = put.json()
    assert body["lender"] == "Banque Populaire"
    assert body["interest_rate"] == "4.500"
    assert body["outstanding"] == 15_000_000
    assert body["payments_remaining"] in (240, 241)
    assert body["schedule"][0]["interest"] == 56_250
    assert body["schedule"][-1]["balance_after"] == 0
    assert body["payoff_date"] == body["schedule"][-1]["date"]

    get = client.get(f"/api/v1/accounts/{loan}/loan")
    assert get.status_code == 200
    assert get.json()["remaining_interest"] == body["remaining_interest"]

    # PUT again updates in place (one row per account).
    again = client.put(f"/api/v1/accounts/{loan}/loan", json={**TERMS, "lender": "Crédit Agricole"})
    assert again.status_code == 200
    assert again.json()["lender"] == "Crédit Agricole"


def test_a_valuation_shortens_the_schedule(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "bob@example.com")
    loan = _loan_account(client)
    before = client.put(f"/api/v1/accounts/{loan}/loan", json=TERMS).json()

    assert (
        client.post(
            f"/api/v1/accounts/{loan}/valuations",
            json={"date": "2026-06-30", "value": -10_000_000},
        ).status_code
        == 201
    )
    after = client.get(f"/api/v1/accounts/{loan}/loan").json()

    assert after["outstanding"] == 10_000_000
    assert after["payments_remaining"] < before["payments_remaining"]
    assert after["remaining_interest"] < before["remaining_interest"]


def test_refused_on_non_loan_accounts_and_missing_details(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "carol@example.com")
    checking = client.post(
        "/api/v1/accounts",
        json={
            "name": "Courant",
            "type": "CHECKING",
            "opening_balance": 0,
            "opening_date": "2026-01-01",
        },
    ).json()["id"]
    loan = _loan_account(client)

    assert client.put(f"/api/v1/accounts/{checking}/loan", json=TERMS).status_code == 422
    assert client.get(f"/api/v1/accounts/{checking}/loan").status_code == 422
    assert client.get(f"/api/v1/accounts/{loan}/loan").status_code == 404
    assert client.delete(f"/api/v1/accounts/{loan}/loan").status_code == 404


def test_terms_that_never_amortise_are_refused(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "dave@example.com")
    loan = _loan_account(client)

    response = client.put(
        f"/api/v1/accounts/{loan}/loan", json={**TERMS, "monthly_payment": 50_000}
    )

    assert response.status_code == 422
    assert response.json()["error"]["details"]["field"] == "monthly_payment"
    assert client.get(f"/api/v1/accounts/{loan}/loan").status_code == 404  # nothing stored


def test_delete_and_user_scoping(client: TestClient, session: Session) -> None:
    _login_fresh_user(client, session, "erin@example.com")
    loan = _loan_account(client)
    client.put(f"/api/v1/accounts/{loan}/loan", json=TERMS)

    client.post("/api/v1/auth/logout")
    _login_fresh_user(client, session, "frank@example.com")
    assert client.get(f"/api/v1/accounts/{loan}/loan").status_code == 404
    assert client.delete(f"/api/v1/accounts/{loan}/loan").status_code == 404

    client.post("/api/v1/auth/logout")
    client.post("/api/v1/auth/login", json={"email": "erin@example.com", "password": "s3cret!"})
    assert client.delete(f"/api/v1/accounts/{loan}/loan").status_code == 204
    assert client.get(f"/api/v1/accounts/{loan}/loan").status_code == 404


def test_original_principal_defaults_to_the_opening_balance(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "principal@example.com")
    loan = _loan_account(client, opening_balance=-1_500_000)
    assert (
        client.put(f"/api/v1/accounts/{loan}/loan", json=TERMS).json()["original_principal"]
        == 1_500_000
    )
    stated = client.put(
        f"/api/v1/accounts/{loan}/loan", json={**TERMS, "original_principal": 2_000_000}
    )
    assert stated.json()["original_principal"] == 2_000_000


def test_debt_payoff_compares_strategies_over_every_loan(
    client: TestClient, session: Session
) -> None:
    _login_fresh_user(client, session, "payoff@example.com")
    mortgage = _loan_account(client, opening_balance=-15_000_000)
    car = _loan_account(client, opening_balance=-1_200_000)
    client.put(f"/api/v1/accounts/{mortgage}/loan", json=TERMS)
    client.put(
        f"/api/v1/accounts/{car}/loan",
        json={**TERMS, "interest_rate": "7.9", "monthly_payment": 30_000},
    )

    response = client.get(
        "/api/v1/reports/debt-payoff", params={"strategy": "avalanche", "extra": 20_000}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["principal_total"] == 16_200_000
    by_account = {loan["account_id"]: loan for loan in body["loans"]}
    assert by_account[car]["order"] == 1  # highest rate first
    assert by_account[car]["payoff_date"] < by_account[mortgage]["payoff_date"]

    baseline, snowball, avalanche = body["comparison"]
    assert (baseline["strategy"], baseline["extra"]) == (None, 0)
    assert avalanche["interest_total"] <= snowball["interest_total"] < baseline["interest_total"]

    snow = client.get("/api/v1/reports/debt-payoff", params={"strategy": "snowball"}).json()
    assert {loan["account_id"]: loan["order"] for loan in snow["loans"]}[car] == 1  # smallest
    assert client.get("/api/v1/reports/debt-payoff", params={"extra": -1}).status_code == 400
