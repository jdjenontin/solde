"""TXN-9 — receipts: allow-listed by content, size-capped, content-addressed,
cleaned up when nothing points at them, and private to their owner."""

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.security import hash_password
from app.models.attachment import AttachmentBlob
from app.models.user import User

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.7\n" + b"0" * 64


def _login(client: TestClient, session: Session, email: str) -> None:
    session.add(User(email=email, password_hash=hash_password("s3cret!")))
    session.commit()
    client.post("/api/v1/auth/login", json={"email": email, "password": "s3cret!"})


def _transaction(client: TestClient) -> str:
    account = client.post(
        "/api/v1/accounts",
        json={"name": "Compte", "type": "CHECKING", "opening_date": "2026-01-01"},
    ).json()["id"]
    return client.post(
        "/api/v1/transactions",
        json={"account_id": account, "date": "2026-03-01", "amount": 5000, "type": "INCOME"},
    ).json()["id"]


def _attach(client: TestClient, txn: str, content: bytes, name: str = "ticket.png"):
    return client.post(
        f"/api/v1/transactions/{txn}/attachments",
        files={"file": (name, content, "application/octet-stream")},
    )


def _blobs(session: Session) -> int:
    session.expire_all()
    return len(session.exec(select(AttachmentBlob)).all())


def test_upload_list_download_and_count(client: TestClient, session: Session) -> None:
    _login(client, session, "receipts@example.com")
    txn = _transaction(client)

    created = _attach(client, txn, PNG, "Ticket café.png")
    assert created.status_code == 201, created.text
    attachment = created.json()
    # The type comes from the bytes, not the client's header.
    assert attachment["content_type"] == "image/png"
    assert attachment["size_bytes"] == len(PNG)

    listed = client.get(f"/api/v1/transactions/{txn}/attachments").json()
    assert [a["id"] for a in listed] == [attachment["id"]]
    assert client.get(f"/api/v1/transactions/{txn}").json()["attachment_count"] == 1

    download = client.get(f"/api/v1/transactions/{txn}/attachments/{attachment['id']}")
    assert download.status_code == 200
    assert download.content == PNG
    assert download.headers["content-type"] == "image/png"
    assert "Ticket%20caf%C3%A9.png" in download.headers["content-disposition"]


def test_allow_list_and_size_cap(client: TestClient, session: Session) -> None:
    _login(client, session, "limits@example.com")
    txn = _transaction(client)
    assert _attach(client, txn, b"MZ\x90\x00 not a receipt", "virus.png").status_code == 422
    too_big = b"%PDF-" + b"0" * (10 * 1024 * 1024)
    assert _attach(client, txn, too_big, "big.pdf").status_code == 422


def test_the_same_file_twice_is_stored_once_and_freed_when_orphaned(
    client: TestClient, session: Session
) -> None:
    _login(client, session, "dedup@example.com")
    first, second = _transaction(client), _transaction(client)
    before = _blobs(session)

    a = _attach(client, first, PDF, "facture.pdf").json()
    b = _attach(client, second, PDF, "facture.pdf").json()
    assert a["sha256"] == b["sha256"]
    assert _blobs(session) == before + 1

    assert client.delete(f"/api/v1/transactions/{first}/attachments/{a['id']}").status_code == 204
    assert _blobs(session) == before + 1  # still used by the second transaction
    # Deleting the transaction cascades its attachment; the blob goes with it.
    assert client.delete(f"/api/v1/transactions/{second}").status_code == 204
    assert _blobs(session) == before


def test_attachments_are_private(client: TestClient, session: Session) -> None:
    _login(client, session, "alice-att@example.com")
    txn = _transaction(client)
    attachment = _attach(client, txn, PNG).json()

    _login(client, session, "bob-att@example.com")
    assert client.get(f"/api/v1/transactions/{txn}/attachments").status_code == 404
    url = f"/api/v1/transactions/{txn}/attachments/{attachment['id']}"
    assert client.get(url).status_code == 404
    assert client.delete(url).status_code == 404
