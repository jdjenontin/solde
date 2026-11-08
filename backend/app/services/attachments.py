"""TXN-9 — receipts on transactions.

Content-addressed: the same file attached twice is one blob. The type is
sniffed from the bytes against an allow-list — the client's header is not
trusted — and the size is capped before anything is stored.
"""

import hashlib
from uuid import UUID

from sqlmodel import Session

from app.core.errors import NotFoundError, UnprocessableError
from app.models.attachment import Attachment, AttachmentBlob
from app.models.user import User
from app.repositories.attachments import AttachmentRepository
from app.repositories.transactions import TransactionRepository

MAX_BYTES = 10 * 1024 * 1024

_SIGNATURES: list[tuple[bytes, str]] = [
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"%PDF-", "application/pdf"),
]


def sniff_content_type(head: bytes) -> str | None:
    for signature, content_type in _SIGNATURES:
        if head.startswith(signature):
            return content_type
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def list_attachments(session: Session, user: User, transaction_id: UUID) -> list[Attachment]:
    TransactionRepository(session).require(user.id, transaction_id)
    return AttachmentRepository(session).list_for_transaction(user.id, transaction_id)


def add_attachment(
    session: Session, user: User, transaction_id: UUID, *, filename: str, content: bytes
) -> Attachment:
    TransactionRepository(session).require(user.id, transaction_id)
    if len(content) > MAX_BYTES:
        raise UnprocessableError("Attachments are limited to 10 MiB.", details={"field": "file"})
    content_type = sniff_content_type(content[:16])
    if content_type is None:
        raise UnprocessableError(
            "Only JPEG, PNG, WebP images and PDF files can be attached.",
            details={"field": "file"},
        )

    sha256 = hashlib.sha256(content).hexdigest()
    repo = AttachmentRepository(session)
    if repo.blob(sha256) is None:
        repo.add_blob(AttachmentBlob(sha256=sha256, content=content, size_bytes=len(content)))
        session.flush()  # no ORM relationship, so order the FK's insert by hand
    attachment = repo.add(
        Attachment(
            user_id=user.id,
            transaction_id=transaction_id,
            filename=filename or "piece-jointe",
            content_type=content_type,
            size_bytes=len(content),
            sha256=sha256,
        )
    )
    session.commit()
    session.refresh(attachment)
    return attachment


def get_attachment(
    session: Session, user: User, transaction_id: UUID, attachment_id: UUID
) -> tuple[Attachment, bytes]:
    repo = AttachmentRepository(session)
    attachment = repo.require(user.id, attachment_id)
    if attachment.transaction_id != transaction_id:
        raise NotFoundError("Attachment not found.")
    blob = repo.blob(attachment.sha256)
    assert blob is not None  # FK-guaranteed
    return attachment, blob.content


def delete_attachment(
    session: Session, user: User, transaction_id: UUID, attachment_id: UUID
) -> None:
    repo = AttachmentRepository(session)
    attachment = repo.require(user.id, attachment_id)
    if attachment.transaction_id != transaction_id:
        raise NotFoundError("Attachment not found.")
    repo.delete(attachment)
    session.flush()
    repo.delete_orphan_blobs()
    session.commit()
