from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Column, ForeignKey, Index, LargeBinary, Text
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow


class AttachmentBlob(SQLModel, table=True):
    """TXN-9 — the bytes of a receipt, content-addressed: the same file
    attached to two transactions is stored once. In Postgres rather than on
    disk because FastAPI Cloud has no persistent filesystem — and so `pg_dump`
    backs receipts up with the rows that point at them."""

    __tablename__ = "attachment_blobs"

    sha256: str = Field(sa_column=Column(Text, primary_key=True))
    content: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
    size_bytes: int
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())


class Attachment(SQLModel, table=True):
    """TXN-9 (v3.2) — a receipt on a transaction. The row is the index; the
    bytes are the blob its `sha256` names. Deleting the transaction cascades
    the row; an orphaned blob is removed by the service in the same unit of
    work."""

    __tablename__ = "attachments"
    __table_args__ = (Index("ix_attachments_user_id_sha256", "user_id", "sha256"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False)
    transaction_id: UUID = Field(
        sa_column=Column(
            ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    #: The original name, for display and download.
    filename: str
    #: Sniffed from the bytes, on an allow-list: image/jpeg|png|webp, application/pdf.
    content_type: str
    size_bytes: int
    sha256: str = Field(sa_column=Column(ForeignKey("attachment_blobs.sha256"), nullable=False))
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
