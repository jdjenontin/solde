"""The redesign's API gaps: rule hit counts and preview, payee usage and alias
provenance, import preview reasons, account recency and flows."""

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User


def _login(client: TestClient, session: Session, email: str) -> None:
    session.add(User(email=email, password_hash=hash_password("s3cret!")))
    session.commit()
    client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"})


def _account(client: TestClient, **extra) -> str:
    body = {
        "name": "Compte",
        "type": "CHECKING",
        "opening_balance": 100_000,
        "opening_date": "2026-01-01",
        **extra,
    }
    return client.post("/api/v1/accounts", json=body).json()["id"]


def _txn(client: TestClient, account: str, day: str, amount: int, **extra) -> dict:
    body = {
        "account_id": account,
        "date": day,
        "amount": amount,
        "type": "INCOME" if amount > 0 else "EXPENSE",
        **extra,
    }
    response = client.post("/api/v1/transactions", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _upload(client: TestClient, account: str, csv: bytes) -> dict:
    response = client.post(
        "/api/v1/imports", data={"account_id": account}, files={"file": ("r.csv", csv, "text/csv")}
    )
    assert response.status_code == 201, response.text
    return response.json()


class TestRules:
    def test_list_carries_match_counts_and_preview_counts_before_saving(
        self, client: TestClient, session: Session
    ) -> None:
        _login(client, session, "rules-gap@example.com")
        account = _account(client)
        category = client.post(
            "/api/v1/categories", json={"name": "Courses", "type": "EXPENSE"}
        ).json()["id"]
        for day in ("2026-03-01", "2026-03-08", "2026-03-15"):
            _txn(client, account, day, -2_000, description="CB LIDL LYON", category_id=category)
        _txn(client, account, "2026-03-02", -1_000, description="BOULANGERIE", category_id=category)
        lidl = [{"field": "DESCRIPTION", "op": "CONTAINS", "value": "lidl"}]

        preview = client.post("/api/v1/rules/preview", json={"conditions": lidl})
        assert preview.status_code == 200, preview.text
        assert preview.json()["match_count"] == 3
        assert [t["date"] for t in preview.json()["sample"]] == [
            "2026-03-15",
            "2026-03-08",
            "2026-03-01",
        ]

        client.post(
            "/api/v1/rules", json={"conditions": lidl, "actions": {"set_category_id": category}}
        )
        (rule,) = client.get("/api/v1/rules").json()
        assert rule["match_count"] == 3


class TestPayees:
    def test_usage_and_alias_provenance(self, client: TestClient, session: Session) -> None:
        _login(client, session, "payees-gap@example.com")
        account = _account(client)
        category = client.post(
            "/api/v1/categories", json={"name": "Courses", "type": "EXPENSE"}
        ).json()["id"]
        _txn(client, account, "2026-03-01", -1_000, payee_name="Lidl", category_id=category)
        _txn(client, account, "2026-03-09", -1_000, payee_name="Lidl", category_id=category)
        (lidl,) = client.get("/api/v1/payees").json()
        assert (lidl["transaction_count"], lidl["last_used"]) == (2, "2026-03-09")

        manual = client.post(
            f"/api/v1/payees/{lidl['id']}/aliases",
            json={"pattern": "LIDL FRANCE", "match_type": "CONTAINS"},
        )
        assert manual.json()["source"] == "MANUAL"

        # Correcting a payee in an import preview teaches the importer.
        preview = _upload(
            client, account, b"Date;Libelle;Montant\n20/03/2026;CB LDL LYON 4412;-5,00\n"
        )
        (row,) = preview["rows"]
        client.post(
            f"/api/v1/imports/{preview['batch_id']}/commit",
            json={
                "rows": [
                    {
                        "row_id": row["row_id"],
                        "action": "import",
                        "payee_id": lidl["id"],
                        "category_id": category,
                    }
                ]
            },
        )
        sources = {
            a["pattern"]: a["source"]
            for a in client.get(f"/api/v1/payees/{lidl['id']}/aliases").json()
        }
        assert sources["LIDL FRANCE"] == "MANUAL"
        assert "IMPORT" in sources.values()
        again = _upload(
            client, account, b"Date;Libelle;Montant\n27/03/2026;CB LDL LYON 9921;-7,00\n"
        )
        assert again["rows"][0]["suggested_payee"]["id"] == lidl["id"]


class TestImportPreview:
    def test_reasons_category_source_and_expiry(self, client: TestClient, session: Session) -> None:
        _login(client, session, "import-gap@example.com")
        account = _account(client)
        category = client.post(
            "/api/v1/categories", json={"name": "Café", "type": "EXPENSE"}
        ).json()["id"]
        _txn(client, account, "2026-03-12", -300, description="CAFE DUPONT", category_id=category)
        client.post("/api/v1/payees", json={"name": "SNCF", "default_category_id": category})
        csv = (
            b"Date;Libelle;Montant\n"
            b"12/03/2026;CAFE DUPONT;-3,00\n"  # stored already
            b"12/03/2026;CAFE DUPONT;-3,00\n"  # its genuine twin, new
            b"14/03/2026;SNCF;-45,00\n"  # payee default category
        )
        preview = _upload(client, account, csv)
        stored, twin, train = preview["rows"]
        assert (stored["classification"], stored["reason"]) == ("DUPLICATE", "FINGERPRINT")
        assert (twin["classification"], twin["reason"]) == ("NEW", "REPEATED_IN_FILE")
        assert (train["suggested_category_id"], train["category_source"]) == (category, "PAYEE")
        assert preview["expires_at"] > "2026"


class TestAccounts:
    def test_recency_fields(self, client: TestClient, session: Session) -> None:
        _login(client, session, "recency@example.com")
        account = _account(client)
        assert client.get(f"/api/v1/accounts/{account}").json()["last_imported_at"] is None
        preview = _upload(client, account, b"Date;Libelle;Montant\n02/03/2026;CB CAFE;-3,00\n")
        client.post(f"/api/v1/imports/{preview['batch_id']}/commit", json={"rows": []})
        txn = client.get("/api/v1/transactions", params={"account_id": account}).json()["data"][0]
        client.patch(f"/api/v1/transactions/{txn['id']}", json={"status": "CLEARED"})
        close = client.post(
            f"/api/v1/accounts/{account}/reconciliations",
            json={
                "statement_date": "2026-03-31",
                "statement_balance": 99_700,
                "transaction_ids": [txn["id"]],
            },
        )
        assert close.status_code == 201, close.text
        read = client.get(f"/api/v1/accounts/{account}").json()
        assert read["last_imported_at"] is not None
        assert read["last_reconciled_on"] == "2026-03-31"

    def test_flows_split_contributions_from_gain(
        self, client: TestClient, session: Session
    ) -> None:
        _login(client, session, "flows@example.com")
        checking = _account(client, opening_balance=500_000)
        pea = _account(client, name="PEA", type="INVESTMENT", opening_balance=0, on_budget=False)
        client.post(
            "/api/v1/transfers",
            json={
                "from_account_id": checking,
                "to_account_id": pea,
                "date": "2026-02-01",
                "amount": 100_000,
            },
        )
        client.post(
            "/api/v1/transfers",
            json={
                "from_account_id": checking,
                "to_account_id": pea,
                "date": "2026-03-01",
                "amount": 50_000,
            },
        )
        client.post(
            f"/api/v1/accounts/{pea}/valuations", json={"date": "2026-03-31", "value": 162_000}
        )

        flows = client.get(
            f"/api/v1/accounts/{pea}/flows", params={"from": "2026-01-01", "to": "2026-03-31"}
        )
        assert flows.status_code == 200, flows.text
        body = flows.json()
        assert body["net_contributions"] == 150_000
        assert (body["balance_start"], body["balance_end"]) == (0, 162_000)
        assert body["gain"] == 12_000
        bad = client.get(
            f"/api/v1/accounts/{pea}/flows", params={"from": "2026-04-01", "to": "2026-03-01"}
        )
        assert bad.status_code == 422


class TestEnvelopeHistory:
    def test_history_average_and_suggestion(self, client: TestClient, session: Session) -> None:
        _login(client, session, "envelope@example.com")
        account = _account(client, opening_balance=500_000)
        courses = client.post(
            "/api/v1/categories", json={"name": "Courses", "type": "EXPENSE"}
        ).json()["id"]
        for month, spent in (("2026-01", -30_000), ("2026-02", -36_000), ("2026-03", -27_000)):
            client.put(
                f"/api/v1/budget/{month}/categories/{courses}", json={"assigned_amount": 30_000}
            )
            _txn(client, account, f"{month}-10", spent, category_id=courses)

        response = client.get(
            f"/api/v1/budget/2026-04/categories/{courses}/history", params={"months": 3}
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert [h["month"] for h in body["history"]] == ["2026-01", "2026-02", "2026-03"]
        # The figures the budget screen showed for each month.
        march = client.get("/api/v1/budget/2026-03").json()["categories"]
        (row,) = [c for c in march if c["category_id"] == courses]
        assert body["history"][-1] == {
            "month": "2026-03",
            "assigned": row["assigned"],
            "activity": row["activity"],
            "available": row["available"],
        }
        assert body["average_activity"] == -31_000
        assert body["suggested_assigned"] == 31_000


class TestSearch:
    def test_palette_finds_envelopes_accounts_payees_and_transactions(
        self, client: TestClient, session: Session
    ) -> None:
        _login(client, session, "search@example.com")
        account = _account(client, name="Livret Restaurant")
        resto = client.post(
            "/api/v1/categories", json={"name": "Restaurants", "type": "EXPENSE"}
        ).json()["id"]
        client.post("/api/v1/categories", json={"name": "Grand restaurant", "type": "EXPENSE"})
        _txn(
            client,
            account,
            "2026-03-01",
            -4_500,
            payee_name="Restaurant Chez Léon",
            category_id=resto,
        )

        body = client.get("/api/v1/search", params={"q": "resta"}).json()
        # Prefix matches rank before inner ones.
        assert [c["name"] for c in body["categories"]][:2] == ["Restaurants", "Grand restaurant"]
        assert [a["name"] for a in body["accounts"]] == ["Livret Restaurant"]
        assert [p["name"] for p in body["payees"]] == ["Restaurant Chez Léon"]
        assert len(body["transactions"]) == 1
        assert client.get("/api/v1/search", params={"q": ""}).status_code == 400


class TestProfile:
    def test_display_name_and_password_change(self, client: TestClient, session: Session) -> None:
        _login(client, session, "me@example.com")
        renamed = client.patch("/api/v1/auth/me", json={"display_name": "Joséphine"})
        assert renamed.json()["display_name"] == "Joséphine"

        wrong = client.patch(
            "/api/v1/auth/me", json={"current_password": "nope", "new_password": "a-new-secret"}
        )
        assert wrong.status_code == 422
        ok = client.patch(
            "/api/v1/auth/me", json={"current_password": "s3cret!", "new_password": "a-new-secret"}
        )
        assert ok.status_code == 200
        client.post("/api/v1/auth/logout")
        login = client.post(
            "/api/v1/auth/login", json={"email": "me@example.com", "password": "a-new-secret"}
        )
        assert login.status_code == 200


class TestBackupStatus:
    def test_reports_the_latest_recorded_run_to_admins(
        self, client: TestClient, session: Session
    ) -> None:
        from app.models.backup_run import BackupRun
        from app.models.enums import UserRole

        session.add(
            User(
                email="admin-bk@example.com",
                password_hash=hash_password("s3cret!"),
                role=UserRole.ADMIN,
            )
        )
        session.add(BackupRun(filename="solde-20261027-030000.dump", size_bytes=123_456))
        session.commit()
        client.post(
            "/api/v1/auth/login", json={"email": "admin-bk@example.com", "password": "s3cret!"}
        )
        body = client.get("/api/v1/system/backup").json()
        assert body["filename"] == "solde-20261027-030000.dump"
        assert body["size_bytes"] == 123_456

        _login(client, session, "member-bk@example.com")
        assert client.get("/api/v1/system/backup").status_code == 403
