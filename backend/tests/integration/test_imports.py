from uuid import uuid4

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.security import hash_password
from app.models.enums import TransactionStatus
from app.models.transaction import Transaction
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


def _make_account(client: TestClient, *, name: str, opening_balance: int = 0) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": name,
            "type": "CHECKING",
            "opening_balance": opening_balance,
            "opening_date": "2026-01-01",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _balance(client: TestClient, account_id: str) -> int:
    return client.get(f"/api/v1/accounts/{account_id}").json()["balance"]


def _setup(session: Session, client: TestClient, *, email: str, opening_balance: int = 100000) -> str:
    _make_user(session, email=email, password="s3cret!")
    _login(client, email=email, password="s3cret!")
    return _make_account(client, name="Compte courant", opening_balance=opening_balance)


def _upload(client: TestClient, *, account_id: str, raw: bytes, filename: str = "statement.csv"):
    content_type = "application/x-ofx" if filename.endswith(".ofx") else "text/csv"
    return client.post(
        "/api/v1/imports",
        data={"account_id": account_id},
        files={"file": (filename, raw, content_type)},
    )


def _ledger(client: TestClient, account_id: str) -> list[dict]:
    resp = client.get("/api/v1/transactions", params={"account_id": account_id})
    assert resp.status_code == 200
    return resp.json()["data"]


def _make_transaction(
    client: TestClient,
    *,
    account_id: str,
    date: str,
    amount: int,
    description: str,
    category_id: str | None = None,
) -> str:
    body = {
        "account_id": account_id,
        "date": date,
        "amount": amount,
        "type": "INCOME" if amount > 0 else "EXPENSE",
        "description": description,
    }
    if category_id is not None:
        body["category_id"] = category_id
    resp = client.post("/api/v1/transactions", json=body)
    assert resp.status_code == 201
    return resp.json()["id"]


def _make_category(client: TestClient, *, name: str, type_: str = "EXPENSE") -> str:
    resp = client.post("/api/v1/categories", json={"name": name, "type": type_})
    assert resp.status_code == 201
    return resp.json()["id"]


def _db_transaction(session: Session, transaction_id: str) -> Transaction:
    txn = session.exec(select(Transaction).where(Transaction.id == transaction_id)).first()
    assert txn is not None
    return txn


CSV_TWO_ROWS = (
    "Date;Libellé;Débit;Crédit\r\n"
    "12/03/2026;CB LECLERC 4412 LYON 12/03;12,34;\r\n"
    "13/03/2026;VIR SALAIRE;;2500,00\r\n"
).encode("latin-1")


def _csv(*rows: tuple[str, str, str]) -> bytes:
    """`rows` of `(date, description, signed_amount)`; positive -> credit
    column, negative -> debit column, matching the default CsvMapping."""
    lines = ["Date;Libellé;Débit;Crédit"]
    for d, desc, amount in rows:
        value = f"{abs(float(amount)):.2f}".replace(".", ",")
        debit, credit = (value, "") if float(amount) < 0 else ("", value)
        lines.append(f"{d};{desc};{debit};{credit}")
    return ("\r\n".join(lines) + "\r\n").encode("latin-1")


OFX_TEMPLATE = (
    "OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\nSECURITY:NONE\n"
    "ENCODING:USASCII\nCHARSET:1252\nCOMPRESSION:NONE\n"
    "OLDFILEUID:NONE\nNEWFILEUID:NONE\n\n"
    "<OFX><SIGNONMSGSRSV1><SONRS><STATUS><CODE>0<SEVERITY>INFO</STATUS>"
    "<DTSERVER>20260101120000<LANGUAGE>ENG</SONRS></SIGNONMSGSRSV1>"
    "<BANKMSGSRSV1><STMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS>"
    "<STMTRS><CURDEF>EUR<BANKACCTFROM><BANKID>12345<ACCTID>67890"
    "<ACCTTYPE>CHECKING</BANKACCTFROM><BANKTRANLIST><DTSTART>20260101"
    "<DTEND>20260131<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260112120000"
    "<TRNAMT>{amount}<FITID>{fitid}<NAME>{name}<MEMO>Statement"
    "</STMTTRN></BANKTRANLIST><LEDGERBAL><BALAMT>1000.00"
    "<DTASOF>20260131120000</LEDGERBAL></STMTRS></STMTTRNRS>"
    "</BANKMSGSRSV1></OFX>"
)


def _ofx(*, amount: str = "-12.34", fitid: str = "FIT001", name: str = "CB LECLERC LYON") -> bytes:
    return OFX_TEMPLATE.format(amount=amount, fitid=fitid, name=name).encode("ascii")


class TestPreviewAndCommit:
    def test_preview_classifies_new_rows_and_commit_creates_transactions(
        self, client: TestClient, session: Session
    ) -> None:
        account_id = _setup(session, client, email="alice@example.com")

        preview = _upload(client, account_id=account_id, raw=CSV_TWO_ROWS)
        assert preview.status_code == 201
        body = preview.json()
        assert body["format"] == "CSV"
        assert body["counts"] == {"new": 2, "duplicate": 0, "review": 0}
        rows = body["rows"]
        assert rows[0]["amount"] == -1234
        assert rows[1]["amount"] == 250000
        assert all(r["classification"] == "NEW" for r in rows)

        commit = client.post(f"/api/v1/imports/{body['batch_id']}/commit", json={"rows": []})
        assert commit.status_code == 200
        assert commit.json()["committed"] == {"new": 2, "skipped": 0, "reconciled": 0}

        assert _balance(client, account_id) == 100000 - 1234 + 250000
        assert len(_ledger(client, account_id)) == 2

    def test_reimporting_same_file_is_idempotent(self, client: TestClient, session: Session) -> None:
        account_id = _setup(session, client, email="bob@example.com")
        first = _upload(client, account_id=account_id, raw=CSV_TWO_ROWS).json()
        client.post(f"/api/v1/imports/{first['batch_id']}/commit", json={"rows": []})

        second = _upload(client, account_id=account_id, raw=CSV_TWO_ROWS).json()
        assert second["counts"] == {"new": 0, "duplicate": 2, "review": 0}
        assert all(r["classification"] == "DUPLICATE" for r in second["rows"])

        commit2 = client.post(f"/api/v1/imports/{second['batch_id']}/commit", json={"rows": []})
        assert commit2.json()["committed"] == {"new": 0, "skipped": 2, "reconciled": 0}
        assert len(_ledger(client, account_id)) == 2

    def test_two_identical_same_day_rows_both_new_then_both_duplicate(
        self, client: TestClient, session: Session
    ) -> None:
        account_id = _setup(session, client, email="carol@example.com")
        raw = _csv(("12/03/2026", "CAFE DUPONT", "-3.00"), ("12/03/2026", "CAFE DUPONT", "-3.00"))

        first = _upload(client, account_id=account_id, raw=raw).json()
        assert first["counts"] == {"new": 2, "duplicate": 0, "review": 0}
        client.post(f"/api/v1/imports/{first['batch_id']}/commit", json={"rows": []})

        second = _upload(client, account_id=account_id, raw=raw).json()
        assert second["counts"] == {"new": 0, "duplicate": 2, "review": 0}

    def test_partial_overlap_file_imports_only_new_rows(
        self, client: TestClient, session: Session
    ) -> None:
        account_id = _setup(session, client, email="dave@example.com")
        first = _upload(
            client, account_id=account_id, raw=_csv(("12/03/2026", "A", "-10.00"))
        ).json()
        client.post(f"/api/v1/imports/{first['batch_id']}/commit", json={"rows": []})

        second_raw = _csv(("12/03/2026", "A", "-10.00"), ("13/03/2026", "B", "-20.00"))
        second = _upload(client, account_id=account_id, raw=second_raw).json()
        assert second["counts"] == {"new": 1, "duplicate": 1, "review": 0}

        commit2 = client.post(f"/api/v1/imports/{second['batch_id']}/commit", json={"rows": []})
        assert commit2.json()["committed"] == {"new": 1, "skipped": 1, "reconciled": 0}
        assert len(_ledger(client, account_id)) == 2


class TestUndo:
    def test_undo_restores_exact_pre_import_balance(self, client: TestClient, session: Session) -> None:
        account_id = _setup(session, client, email="erin@example.com", opening_balance=100000)
        preview = _upload(client, account_id=account_id, raw=CSV_TWO_ROWS).json()
        client.post(f"/api/v1/imports/{preview['batch_id']}/commit", json={"rows": []})
        assert _balance(client, account_id) != 100000

        undo = client.delete(f"/api/v1/imports/{preview['batch_id']}")
        assert undo.status_code == 204
        assert _balance(client, account_id) == 100000
        assert _ledger(client, account_id) == []

    def test_undo_of_unknown_batch_is_404(self, client: TestClient, session: Session) -> None:
        _setup(session, client, email="frank@example.com")
        assert client.delete(f"/api/v1/imports/{uuid4()}").status_code == 404


class TestOfx:
    def test_ofx_import_uses_fitid_for_dedup(self, client: TestClient, session: Session) -> None:
        account_id = _setup(session, client, email="grace@example.com")
        raw = _ofx()

        preview = _upload(client, account_id=account_id, raw=raw, filename="statement.ofx").json()
        assert preview["format"] == "OFX"
        assert preview["counts"] == {"new": 1, "duplicate": 0, "review": 0}
        assert preview["rows"][0]["amount"] == -1234
        client.post(f"/api/v1/imports/{preview['batch_id']}/commit", json={"rows": []})

        reimport = _upload(client, account_id=account_id, raw=raw, filename="statement.ofx").json()
        assert reimport["counts"] == {"new": 0, "duplicate": 1, "review": 0}


class TestCommitDecisions:
    def test_row_can_be_reclassified_with_explicit_category_and_payee(
        self, client: TestClient, session: Session
    ) -> None:
        account_id = _setup(session, client, email="heidi@example.com")
        category = client.post(
            "/api/v1/categories", json={"name": "Alimentation", "type": "EXPENSE"}
        )
        assert category.status_code == 201
        category_id = category.json()["id"]

        preview = _upload(
            client, account_id=account_id, raw=_csv(("12/03/2026", "CAFE DUPONT", "-3.00"))
        ).json()
        row_id = preview["rows"][0]["row_id"]

        commit = client.post(
            f"/api/v1/imports/{preview['batch_id']}/commit",
            json={
                "rows": [
                    {
                        "row_id": row_id,
                        "action": "import",
                        "category_id": category_id,
                        "payee_name": "Le Petit Café",
                    }
                ]
            },
        )
        assert commit.status_code == 200
        [txn] = _ledger(client, account_id)
        assert txn["category_id"] == category_id

        payees = client.get("/api/v1/payees").json()
        payee = next(p for p in payees if p["name"] == "Le Petit Café")
        assert txn["payee_id"] == payee["id"]

    def test_needs_review_row_can_be_skipped_by_the_user(
        self, client: TestClient, session: Session
    ) -> None:
        account_id = _setup(session, client, email="ivan@example.com")
        stored_raw = _csv(("10/03/2026", "ABONNEMENT NETFLIX PARIS", "-15.00"))
        first = _upload(client, account_id=account_id, raw=stored_raw).json()
        client.post(f"/api/v1/imports/{first['batch_id']}/commit", json={"rows": []})

        near_match_raw = _csv(("12/03/2026", "ABONNEMENT NETFLIX LYON", "-15.00"))
        preview = _upload(client, account_id=account_id, raw=near_match_raw).json()
        assert preview["counts"] == {"new": 0, "duplicate": 0, "review": 1}
        row_id = preview["rows"][0]["row_id"]

        commit = client.post(
            f"/api/v1/imports/{preview['batch_id']}/commit",
            json={"rows": [{"row_id": row_id, "action": "skip"}]},
        )
        assert commit.json()["committed"] == {"new": 0, "skipped": 1, "reconciled": 0}
        assert len(_ledger(client, account_id)) == 1


class TestScoping:
    def test_import_batch_is_scoped_per_user(self, client: TestClient, session: Session) -> None:
        account_id = _setup(session, client, email="judy@example.com")
        preview = _upload(client, account_id=account_id, raw=CSV_TWO_ROWS).json()

        _make_user(session, email="mallory@example.com", password="s3cret!")
        _login(client, email="mallory@example.com", password="s3cret!")
        assert client.get(f"/api/v1/imports/{preview['batch_id']}").status_code == 404
        assert client.delete(f"/api/v1/imports/{preview['batch_id']}").status_code == 404


class TestManualFingerprint:
    def test_manual_transaction_gets_a_fingerprint(self, client: TestClient, session: Session) -> None:
        account_id = _setup(session, client, email="kim@example.com")
        category_id = _make_category(client, name="Alimentation")
        txn_id = _make_transaction(
            client,
            account_id=account_id,
            date="2026-03-10",
            amount=-1000,
            description="Diner avec Marie",
            category_id=category_id,
        )
        db_txn = _db_transaction(session, txn_id)
        assert db_txn.fingerprint is not None


class TestReconcile:
    def test_manual_entry_vs_bank_description_is_needs_review(
        self, client: TestClient, session: Session
    ) -> None:
        account_id = _setup(session, client, email="liam@example.com")
        category_id = _make_category(client, name="Restaurants")
        manual_id = _make_transaction(
            client,
            account_id=account_id,
            date="2026-01-10",
            amount=-1234,
            description="Diner avec Marie",
            category_id=category_id,
        )

        raw = _ofx(amount="-12.34", fitid="FIT-BISTRO-1", name="CB LE BISTROT 4412")
        preview = _upload(client, account_id=account_id, raw=raw, filename="statement.ofx").json()
        assert preview["counts"] == {"new": 0, "duplicate": 0, "review": 1}
        assert preview["rows"][0]["matched_transaction_id"] == manual_id

    def test_confirming_reconcile_enriches_manual_row_without_duplicating(
        self, client: TestClient, session: Session
    ) -> None:
        account_id = _setup(session, client, email="mia@example.com", opening_balance=100000)
        category_id = _make_category(client, name="Restaurants")
        manual_id = _make_transaction(
            client,
            account_id=account_id,
            date="2026-01-10",
            amount=-1234,
            description="Diner avec Marie",
            category_id=category_id,
        )
        balance_before = _balance(client, account_id)

        raw = _ofx(amount="-12.34", fitid="FIT-BISTRO-1", name="CB LE BISTROT 4412")
        preview = _upload(client, account_id=account_id, raw=raw, filename="statement.ofx").json()
        row_id = preview["rows"][0]["row_id"]

        commit = client.post(
            f"/api/v1/imports/{preview['batch_id']}/commit",
            json={"rows": [{"row_id": row_id, "action": "reconcile"}]},
        )
        assert commit.status_code == 200
        assert commit.json()["committed"] == {"new": 0, "skipped": 0, "reconciled": 1}

        ledger = _ledger(client, account_id)
        assert len(ledger) == 1
        assert ledger[0]["id"] == manual_id
        assert _balance(client, account_id) == balance_before

        db_txn = _db_transaction(session, manual_id)
        assert db_txn.external_id == "FIT-BISTRO-1"
        assert db_txn.original_description == "CB LE BISTROT 4412 Statement"
        assert db_txn.status == TransactionStatus.RECONCILED

    def test_reimporting_after_reconcile_matches_on_external_id(
        self, client: TestClient, session: Session
    ) -> None:
        account_id = _setup(session, client, email="noah@example.com")
        category_id = _make_category(client, name="Restaurants")
        manual_id = _make_transaction(
            client,
            account_id=account_id,
            date="2026-01-10",
            amount=-1234,
            description="Diner avec Marie",
            category_id=category_id,
        )
        raw = _ofx(amount="-12.34", fitid="FIT-BISTRO-1", name="CB LE BISTROT 4412")
        preview = _upload(client, account_id=account_id, raw=raw, filename="statement.ofx").json()
        row_id = preview["rows"][0]["row_id"]
        client.post(
            f"/api/v1/imports/{preview['batch_id']}/commit",
            json={"rows": [{"row_id": row_id, "action": "reconcile"}]},
        )

        reimport = _upload(client, account_id=account_id, raw=raw, filename="statement.ofx").json()
        assert reimport["counts"] == {"new": 0, "duplicate": 1, "review": 0}
        assert reimport["rows"][0]["matched_transaction_id"] == manual_id
        assert len(_ledger(client, account_id)) == 1


class TestTransferExclusion:
    def test_transfer_leg_is_never_a_dedup_candidate(
        self, client: TestClient, session: Session
    ) -> None:
        account_id = _setup(session, client, email="olga@example.com", opening_balance=100000)
        savings_id = _make_account(client, name="Livret", opening_balance=0)
        transfer = client.post(
            "/api/v1/transfers",
            json={
                "from_account_id": account_id,
                "to_account_id": savings_id,
                "amount": 2000,
                "date": "2026-03-10",
                "note": "épargne",
            },
        )
        assert transfer.status_code == 201

        # Same amount/date as the outgoing transfer leg — must not be
        # treated as a dedup/fuzzy candidate against it.
        raw = _csv(("10/03/2026", "SOME EXPENSE", "-20.00"))
        preview = _upload(client, account_id=account_id, raw=raw).json()
        assert preview["counts"] == {"new": 1, "duplicate": 0, "review": 0}
        assert preview["rows"][0]["matched_transaction_id"] is None
