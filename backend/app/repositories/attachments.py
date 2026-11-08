from uuid import UUID

from sqlalchemy import delete, func, select

from app.models.attachment import Attachment, AttachmentBlob
from app.repositories.base import ScopedRepository


class AttachmentRepository(ScopedRepository[Attachment]):
    model = Attachment
    label = "Attachment"
    default_order = (Attachment.created_at,)

    def list_for_transaction(self, user_id: UUID, transaction_id: UUID) -> list[Attachment]:
        return self.all(user_id, Attachment.transaction_id == transaction_id)

    def counts(self, transaction_ids: list[UUID]) -> dict[UUID, int]:
        """`TransactionRead.attachment_count` — one query for a whole page."""
        if not transaction_ids:
            return {}
        rows = self.session.exec(
            select(Attachment.transaction_id, func.count())
            .where(Attachment.transaction_id.in_(transaction_ids))
            .group_by(Attachment.transaction_id)
        ).all()
        return {transaction_id: int(count) for transaction_id, count in rows}

    def blob(self, sha256: str) -> AttachmentBlob | None:
        return self.session.get(AttachmentBlob, sha256)

    def add_blob(self, blob: AttachmentBlob) -> None:
        self.session.add(blob)

    def delete_orphan_blobs(self) -> None:
        """Content-addressed bytes nothing points at any more — after a
        detach, or once a deleted transaction's rows have cascaded. Call after
        a flush, inside the deleting unit of work."""
        self.session.exec(
            delete(AttachmentBlob).where(
                AttachmentBlob.sha256.not_in(select(Attachment.sha256).distinct())
            )
        )
