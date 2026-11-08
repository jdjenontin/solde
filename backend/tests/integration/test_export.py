"""DATA-1 — the full per-user export, JSON and CSV."""

import csv
import io
import zipfile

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


def _make_account(client: TestClient, *, name: str = "Compte courant") -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": name,
            "type": "CHECKING",
            "opening_balance": 100000,
            "opening_date": "2026-01-01",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _make_category(client: TestClient, *, name: str, type_: str = "EXPENSE") -> str:
    response = client.post("/api/v1/categories", json={"name": name, "type": type_})
    assert response.status_code == 201
    return response.json()["id"]


def _seed_ledger(client: TestClient) -> dict[str, str]:
    account_id = _make_account(client)
    category_id = _make_category(client, name="Santé")
    tag_id = client.post("/api/v1/tags", json={"name": "remboursable"}).json()["id"]

    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "date": "2026-03-04",
            "amount": -2599,
            "type": "EXPENSE",
            "category_id": category_id,
            "description": "Pharmacie de la gare",
            "payee_name": "Pharmacie",
            "tag_ids": [tag_id],
        },
    )
    assert response.status_code == 201, response.text
    return {
        "account_id": account_id,
        "category_id": category_id,
        "tag_id": tag_id,
        "transaction_id": response.json()["id"],
    }


def test_json_export_contains_the_users_data(client: TestClient, session: Session) -> None:
    _make_user(session, email="alice@example.com", password="s3cret!")
    _login(client, email="alice@example.com", password="s3cret!")
    seeded = _seed_ledger(client)

    response = client.get("/api/v1/export?format=json")
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith("attachment; filename=")
    body = response.json()

    assert body["user"]["email"] == "alice@example.com"
    assert [a["id"] for a in body["accounts"]] == [seeded["account_id"]]
    assert seeded["category_id"] in {c["id"] for c in body["categories"]}
    assert [t["id"] for t in body["transactions"]] == [seeded["transaction_id"]]
    # Money stays integer centimes all the way out of the app.
    assert body["transactions"][0]["amount"] == -2599
    assert body["transaction_tags"] == [
        {"transaction_id": seeded["transaction_id"], "tag_id": seeded["tag_id"]}
    ]


def test_export_never_includes_the_password_hash(client: TestClient, session: Session) -> None:
    _make_user(session, email="bob@example.com", password="s3cret!")
    _login(client, email="bob@example.com", password="s3cret!")

    response = client.get("/api/v1/export?format=json")
    assert response.status_code == 200
    assert "password_hash" not in response.json()["user"]
    assert "password_hash" not in response.text


def _no_ids_from(body: dict, other: dict[str, str]) -> bool:
    """No id belonging to the other user leaks into this export."""
    ids = {t["id"] for t in body["transactions"]} | {a["id"] for a in body["accounts"]}
    return not (ids & set(other.values()))


def test_export_is_scoped_to_the_authenticated_user(client: TestClient, session: Session) -> None:
    _make_user(session, email="carol@example.com", password="s3cret!")
    _login(client, email="carol@example.com", password="s3cret!")
    carol = _seed_ledger(client)

    _make_user(session, email="dave@example.com", password="s3cret!")
    _login(client, email="dave@example.com", password="s3cret!")

    body = client.get("/api/v1/export?format=json").json()
    assert body["user"]["email"] == "dave@example.com"
    assert body["accounts"] == []
    assert body["transactions"] == []
    assert _no_ids_from(body, carol)


def test_export_requires_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/export?format=json").status_code == 401


def test_csv_export_is_a_zip_with_one_file_per_table(
    client: TestClient, session: Session
) -> None:
    _make_user(session, email="erin@example.com", password="s3cret!")
    _login(client, email="erin@example.com", password="s3cret!")
    seeded = _seed_ledger(client)

    response = client.get("/api/v1/export?format=csv")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"].endswith('.zip"')

    archive = zipfile.ZipFile(io.BytesIO(response.content))
    names = set(archive.namelist())
    assert {
        "users.csv",
        "accounts.csv",
        "categories.csv",
        "category_allocations.csv",
        "payees.csv",
        "tags.csv",
        "transactions.csv",
        "transaction_splits.csv",
        "transaction_tags.csv",
        "savings_goals.csv",
        "scheduled_transactions.csv",
        "rules.csv",
        "payee_aliases.csv",
        # v3.1 tables a hand-kept list of exports once missed.
        "account_valuations.csv",
        "loan_details.csv",
        "reconciliations.csv",
        "recurring_suggestion_dismissals.csv",
        "scheduled_occurrence_skips.csv",
        "attachments.csv",
        "saved_searches.csv",
        "README.txt",
    } == names

    rows = list(
        csv.DictReader(io.StringIO(archive.read("transactions.csv").decode("utf-8-sig")))
    )
    assert len(rows) == 1
    assert rows[0]["id"] == seeded["transaction_id"]
    assert rows[0]["amount"] == "-2599"
    assert rows[0]["description"] == "Pharmacie de la gare"
    # An absent optional column is an empty cell, not the string "None".
    assert rows[0]["external_id"] == ""

    # Accented French data survives the round trip (the BOM is what makes
    # Excel read it as UTF-8).
    categories_csv = archive.read("categories.csv")
    assert categories_csv.startswith(b"\xef\xbb\xbf")
    assert "Santé" in categories_csv.decode("utf-8-sig")
