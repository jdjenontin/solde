"""RULE-1/2/3 — rules on import and on manual entry, retroactive apply, and
payee normalisation."""

import io

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.user import User


def _login_fresh_user(client: TestClient, session: Session, email: str) -> None:
    session.add(User(email=email, password_hash=hash_password("s3cret!")))
    session.commit()
    assert (
        client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"}).status_code
        == 200
    )


def _make_account(client: TestClient) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Compte courant",
            "type": "CHECKING",
            "opening_balance": 500000,
            "opening_date": "2020-01-01",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _make_category(client: TestClient, *, name: str, type_: str = "EXPENSE") -> str:
    response = client.post("/api/v1/categories", json={"name": name, "type": type_})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _make_tag(client: TestClient, name: str) -> str:
    response = client.post("/api/v1/tags", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _make_rule(client: TestClient, **body) -> dict:
    response = client.post("/api/v1/rules", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _contains(value: str, field: str = "DESCRIPTION") -> dict:
    return {"field": field, "op": "CONTAINS", "value": value}


def _transaction(client: TestClient, **body) -> dict:
    response = client.post("/api/v1/transactions", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _setup(client: TestClient, session: Session, email: str) -> tuple[str, str]:
    _login_fresh_user(client, session, email)
    return _make_account(client), _make_category(client, name="Courses")


class TestCrud:
    def test_create_and_list_in_priority_order(self, client: TestClient, session: Session) -> None:
        _, category = _setup(client, session, "alice@example.com")
        _make_rule(
            client,
            name="catch-all",
            priority=10,
            conditions=[_contains("CB")],
            actions={"set_category_id": category},
        )
        _make_rule(
            client,
            name="specific",
            priority=1,
            conditions=[_contains("LECLERC")],
            actions={"set_category_id": category},
        )

        listed = client.get("/api/v1/rules").json()
        assert [r["name"] for r in listed] == ["specific", "catch-all"]

    def test_a_rule_pointing_at_a_missing_category_is_rejected(
        self, client: TestClient, session: Session
    ) -> None:
        _setup(client, session, "bob@example.com")
        response = client.post(
            "/api/v1/rules",
            json={
                "conditions": [_contains("LECLERC")],
                "actions": {"set_category_id": "00000000-0000-0000-0000-000000000000"},
            },
        )
        assert response.status_code == 404

    def test_a_broken_regex_is_rejected_at_save_time(
        self, client: TestClient, session: Session
    ) -> None:
        _, category = _setup(client, session, "carol@example.com")
        response = client.post(
            "/api/v1/rules",
            json={
                "conditions": [{"field": "DESCRIPTION", "op": "REGEX", "value": "([unclosed"}],
                "actions": {"set_category_id": category},
            },
        )
        assert response.status_code == 400

    def test_a_rule_that_does_nothing_is_rejected(
        self, client: TestClient, session: Session
    ) -> None:
        _setup(client, session, "dave@example.com")
        response = client.post(
            "/api/v1/rules", json={"conditions": [_contains("X")], "actions": {}}
        )
        assert response.status_code == 400

    def test_update_and_delete(self, client: TestClient, session: Session) -> None:
        _, category = _setup(client, session, "erin@example.com")
        rule = _make_rule(
            client, conditions=[_contains("LECLERC")], actions={"set_category_id": category}
        )

        patched = client.patch(f"/api/v1/rules/{rule['id']}", json={"is_active": False})
        assert patched.status_code == 200
        assert patched.json()["is_active"] is False

        assert client.delete(f"/api/v1/rules/{rule['id']}").status_code == 204
        assert client.get("/api/v1/rules").json() == []

    def test_rules_are_scoped_to_the_user(self, client: TestClient, session: Session) -> None:
        _, category = _setup(client, session, "frank@example.com")
        rule = _make_rule(
            client, conditions=[_contains("LECLERC")], actions={"set_category_id": category}
        )

        _login_fresh_user(client, session, "grace@example.com")
        assert client.get("/api/v1/rules").json() == []
        assert client.patch(f"/api/v1/rules/{rule['id']}", json={"priority": 5}).status_code == 404
        assert client.delete(f"/api/v1/rules/{rule['id']}").status_code == 404


class TestManualEntry:
    def test_a_rule_categorises_an_uncategorised_expense(
        self, client: TestClient, session: Session
    ) -> None:
        account, category = _setup(client, session, "heidi@example.com")
        _make_rule(
            client, conditions=[_contains("LECLERC")], actions={"set_category_id": category}
        )

        # No category_id — normally a 422 for an expense; the rule supplies it.
        txn = _transaction(
            client,
            account_id=account,
            date="2026-03-05",
            amount=-4599,
            type="EXPENSE",
            description="CB LECLERC 4412 LYON",
        )
        assert txn["category_id"] == category

    def test_a_rule_never_overrides_what_the_user_typed(
        self, client: TestClient, session: Session
    ) -> None:
        """The rule matches, but the user was explicit — the user wins."""
        account, category = _setup(client, session, "ivan@example.com")
        chosen = _make_category(client, name="Restaurants")
        _make_rule(
            client, conditions=[_contains("LECLERC")], actions={"set_category_id": category}
        )

        txn = _transaction(
            client,
            account_id=account,
            date="2026-03-05",
            amount=-4599,
            type="EXPENSE",
            category_id=chosen,
            description="CB LECLERC 4412 LYON",
        )
        assert txn["category_id"] == chosen

    def test_a_rule_adds_tags(self, client: TestClient, session: Session) -> None:
        account, category = _setup(client, session, "judy@example.com")
        tag = _make_tag(client, "remboursable")
        _make_rule(
            client,
            conditions=[_contains("PHARMACIE")],
            actions={"set_category_id": category, "add_tag_ids": [tag]},
        )

        txn = _transaction(
            client,
            account_id=account,
            date="2026-03-05",
            amount=-2599,
            type="EXPENSE",
            description="CB PHARMACIE DE LA GARE",
        )
        assert txn["tag_ids"] == [tag]

    def test_an_inactive_rule_does_nothing(self, client: TestClient, session: Session) -> None:
        account, category = _setup(client, session, "kate@example.com")
        _make_rule(
            client,
            conditions=[_contains("LECLERC")],
            actions={"set_category_id": category},
            is_active=False,
        )

        response = client.post(
            "/api/v1/transactions",
            json={
                "account_id": account,
                "date": "2026-03-05",
                "amount": -4599,
                "type": "EXPENSE",
                "description": "CB LECLERC",
            },
        )
        assert response.status_code == 422  # still an uncategorised expense

    def test_a_rule_cannot_put_an_expense_category_on_income(
        self, client: TestClient, session: Session
    ) -> None:
        """One classification axis: a rule must never produce an invalid row."""
        account, expense_category = _setup(client, session, "leo@example.com")
        _make_rule(
            client,
            conditions=[_contains("VIREMENT")],
            actions={"set_category_id": expense_category},
        )

        txn = _transaction(
            client,
            account_id=account,
            date="2026-03-05",
            amount=300000,
            type="INCOME",
            description="VIREMENT SALAIRE",
        )
        assert txn["category_id"] is None


class TestRetroactiveApply:
    def test_dry_run_reports_without_writing(self, client: TestClient, session: Session) -> None:
        account, _ = _setup(client, session, "mia@example.com")
        income = _make_category(client, name="Salaire", type_="INCOME")
        txn = _transaction(
            client,
            account_id=account,
            date="2026-03-05",
            amount=300000,
            type="INCOME",
            description="VIREMENT SALAIRE ACME",
        )
        assert txn["category_id"] is None
        _make_rule(client, conditions=[_contains("SALAIRE")], actions={"set_category_id": income})

        preview = client.post("/api/v1/rules/apply", json={"dry_run": True}).json()
        assert preview["matched"] == 1
        assert preview["changed"] == 1
        assert preview["dry_run"] is True
        assert preview["changes"][0]["set_category_id"] == income
        # Nothing was written.
        assert client.get(f"/api/v1/transactions/{txn['id']}").json()["category_id"] is None

    def test_apply_writes_the_changes(self, client: TestClient, session: Session) -> None:
        account, _ = _setup(client, session, "nina@example.com")
        income = _make_category(client, name="Salaire", type_="INCOME")
        txn = _transaction(
            client,
            account_id=account,
            date="2026-03-05",
            amount=300000,
            type="INCOME",
            description="VIREMENT SALAIRE ACME",
        )
        _make_rule(client, conditions=[_contains("SALAIRE")], actions={"set_category_id": income})

        result = client.post("/api/v1/rules/apply", json={}).json()
        assert result["changed"] == 1
        assert client.get(f"/api/v1/transactions/{txn['id']}").json()["category_id"] == income

    def test_only_uncategorised_protects_hand_categorised_rows(
        self, client: TestClient, session: Session
    ) -> None:
        account, _ = _setup(client, session, "omar@example.com")
        income = _make_category(client, name="Salaire", type_="INCOME")
        other = _make_category(client, name="Revenus complémentaires", type_="INCOME")
        txn = _transaction(
            client,
            account_id=account,
            date="2026-03-05",
            amount=300000,
            type="INCOME",
            description="VIREMENT SALAIRE ACME",
            category_id=other,
        )
        _make_rule(client, conditions=[_contains("SALAIRE")], actions={"set_category_id": income})

        default_run = client.post("/api/v1/rules/apply", json={}).json()
        assert default_run["changed"] == 0
        assert client.get(f"/api/v1/transactions/{txn['id']}").json()["category_id"] == other

        # Opting out of the guard does overwrite.
        forced = client.post("/api/v1/rules/apply", json={"only_uncategorised": False}).json()
        assert forced["changed"] == 1
        assert client.get(f"/api/v1/transactions/{txn['id']}").json()["category_id"] == income

    def test_the_date_filter_scopes_the_run(self, client: TestClient, session: Session) -> None:
        account, _ = _setup(client, session, "paul@example.com")
        income = _make_category(client, name="Salaire", type_="INCOME")
        for day in ("2026-01-05", "2026-03-05"):
            _transaction(
                client,
                account_id=account,
                date=day,
                amount=300000,
                type="INCOME",
                description="VIREMENT SALAIRE ACME",
            )
        _make_rule(client, conditions=[_contains("SALAIRE")], actions={"set_category_id": income})

        result = client.post(
            "/api/v1/rules/apply", json={"date_from": "2026-02-01", "date_to": "2026-12-31"}
        ).json()
        assert result["examined"] == 1
        assert result["changed"] == 1

    def test_transfers_are_never_touched(self, client: TestClient, session: Session) -> None:
        """A transfer leg carries no category by definition."""
        account, category = _setup(client, session, "rosa@example.com")
        savings = client.post(
            "/api/v1/accounts",
            json={
                "name": "Livret",
                "type": "SAVINGS",
                "opening_balance": 0,
                "opening_date": "2020-01-01",
            },
        ).json()["id"]
        assert (
            client.post(
                "/api/v1/transfers",
                json={
                    "from_account_id": account,
                    "to_account_id": savings,
                    "date": "2026-03-10",
                    "amount": 50000,
                },
            ).status_code
            == 201
        )
        _make_rule(
            client,
            conditions=[{"field": "AMOUNT", "op": "RANGE", "amount_max": 0}],
            actions={"set_category_id": category},
        )

        result = client.post("/api/v1/rules/apply", json={}).json()
        assert result["changed"] == 0


class TestPayeeAliases:
    def test_create_normalises_the_pattern(self, client: TestClient, session: Session) -> None:
        _setup(client, session, "sam@example.com")
        payee = client.post("/api/v1/payees", json={"name": "Leclerc"}).json()

        alias = client.post(
            f"/api/v1/payees/{payee['id']}/aliases", json={"pattern": "Leclerc Lyon 4412"}
        )
        assert alias.status_code == 201, alias.text
        # Uppercased, digit runs dropped — the form the bank string arrives in.
        assert alias.json()["pattern"] == "LECLERC LYON"

    def test_one_pattern_cannot_mean_two_payees(
        self, client: TestClient, session: Session
    ) -> None:
        _setup(client, session, "tara@example.com")
        first = client.post("/api/v1/payees", json={"name": "Leclerc"}).json()
        second = client.post("/api/v1/payees", json={"name": "Leclerc Drive"}).json()
        assert (
            client.post(
                f"/api/v1/payees/{first['id']}/aliases", json={"pattern": "LECLERC"}
            ).status_code
            == 201
        )

        clash = client.post(
            f"/api/v1/payees/{second['id']}/aliases", json={"pattern": "leclerc"}
        )
        assert clash.status_code == 422

    def test_merging_a_payee_teaches_the_importer_its_name(
        self, client: TestClient, session: Session
    ) -> None:
        """RULE-3's learning loop: the messy name becomes an alias of the
        survivor, so the next import resolves it without asking again."""
        _setup(client, session, "ugo@example.com")
        clean = client.post("/api/v1/payees", json={"name": "Leclerc"}).json()
        messy = client.post("/api/v1/payees", json={"name": "CB LECLERC 4412 LYON"}).json()

        merged = client.post(
            f"/api/v1/payees/{clean['id']}/merge", json={"source_payee_ids": [messy["id"]]}
        )
        assert merged.status_code == 200, merged.text

        aliases = client.get(f"/api/v1/payees/{clean['id']}/aliases").json()
        assert "LECLERC LYON" in [a["pattern"] for a in aliases]

    def test_delete(self, client: TestClient, session: Session) -> None:
        _setup(client, session, "vera@example.com")
        payee = client.post("/api/v1/payees", json={"name": "Leclerc"}).json()
        alias = client.post(
            f"/api/v1/payees/{payee['id']}/aliases", json={"pattern": "LECLERC"}
        ).json()

        assert (
            client.delete(f"/api/v1/payees/{payee['id']}/aliases/{alias['id']}").status_code == 204
        )
        assert client.get(f"/api/v1/payees/{payee['id']}/aliases").json() == []


CSV = (
    "Date;Libellé;Débit;Crédit\n"
    "05/03/2026;CB LECLERC 4412 LYON;45,99;\n"
    "06/03/2026;VIREMENT SALAIRE ACME;;3000,00\n"
    "07/03/2026;FRAIS TENUE DE COMPTE;2,00;\n"
)


def _preview(client: TestClient, account_id: str) -> dict:
    response = client.post(
        "/api/v1/imports",
        data={"account_id": account_id},
        files={"file": ("releve.csv", io.BytesIO(CSV.encode("utf-8")), "text/csv")},
    )
    assert response.status_code == 201, response.text
    return response.json()


class TestImportIntegration:
    def test_rules_run_before_the_preview(self, client: TestClient, session: Session) -> None:
        """The user reviews the *result* of their rules, not raw rows."""
        account, groceries = _setup(client, session, "wes@example.com")
        _make_rule(
            client, conditions=[_contains("LECLERC")], actions={"set_category_id": groceries}
        )

        preview = _preview(client, account)
        row = next(r for r in preview["rows"] if "LECLERC" in r["raw_description"])
        assert row["suggested_category_id"] == groceries
        assert row["matched_rule_id"] is not None

    def test_an_exclude_rule_defaults_the_row_to_skip(
        self, client: TestClient, session: Session
    ) -> None:
        account, _ = _setup(client, session, "xena@example.com")
        _make_rule(client, conditions=[_contains("FRAIS TENUE")], actions={"exclude": True})

        preview = _preview(client, account)
        excluded = next(r for r in preview["rows"] if "FRAIS TENUE" in r["raw_description"])
        assert excluded["excluded_by_rule"] is True

        committed = client.post(
            f"/api/v1/imports/{preview['batch_id']}/commit", json={"rows": []}
        )
        assert committed.status_code == 200, committed.text
        counts = committed.json()["committed"]
        assert counts["new"] == 2
        assert counts["skipped"] == 1
        descriptions = [
            t["description"] or "" for t in client.get("/api/v1/transactions").json()["data"]
        ]
        assert not any("FRAIS TENUE" in d for d in descriptions)

    def test_an_exclude_rule_is_only_a_default_the_user_can_override(
        self, client: TestClient, session: Session
    ) -> None:
        """A rule silently swallowing a real transaction is the failure mode
        that makes people distrust an importer — so the row is still offered."""
        account, _ = _setup(client, session, "yann@example.com")
        _make_rule(client, conditions=[_contains("FRAIS TENUE")], actions={"exclude": True})

        preview = _preview(client, account)
        excluded = next(r for r in preview["rows"] if "FRAIS TENUE" in r["raw_description"])

        committed = client.post(
            f"/api/v1/imports/{preview['batch_id']}/commit",
            json={"rows": [{"row_id": excluded["row_id"], "action": "import"}]},
        )
        assert committed.json()["committed"]["new"] == 3

    def test_rule_tags_land_on_the_imported_transaction(
        self, client: TestClient, session: Session
    ) -> None:
        account, groceries = _setup(client, session, "zoe@example.com")
        tag = _make_tag(client, "courses")
        _make_rule(
            client,
            conditions=[_contains("LECLERC")],
            actions={"set_category_id": groceries, "add_tag_ids": [tag]},
        )

        preview = _preview(client, account)
        assert client.post(
            f"/api/v1/imports/{preview['batch_id']}/commit", json={"rows": []}
        ).status_code == 200

        rows = client.get("/api/v1/transactions").json()["data"]
        leclerc = next(t for t in rows if t["category_id"] == groceries)
        assert leclerc["tag_ids"] == [tag]

    def test_a_payee_alias_resolves_a_messy_bank_string(
        self, client: TestClient, session: Session
    ) -> None:
        account, _ = _setup(client, session, "adam@example.com")
        payee = client.post("/api/v1/payees", json={"name": "E.Leclerc"}).json()
        assert (
            client.post(
                f"/api/v1/payees/{payee['id']}/aliases", json={"pattern": "LECLERC"}
            ).status_code
            == 201
        )

        preview = _preview(client, account)
        row = next(r for r in preview["rows"] if "LECLERC" in r["raw_description"])
        assert row["suggested_payee"]["id"] == payee["id"]
        assert row["suggested_payee"]["name"] == "E.Leclerc"

    def test_rules_require_authentication(self, raw_client: TestClient) -> None:
        assert raw_client.get("/api/v1/rules").status_code == 401
