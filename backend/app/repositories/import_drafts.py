from datetime import datetime
from uuid import UUID

from sqlalchemy import delete

from app.models.import_draft import ImportDraft
from app.repositories.base import ScopedRepository


class ImportDraftRepository(ScopedRepository[ImportDraft]):
    model = ImportDraft
    label = "Import batch"

    def get_live(
        self, user_id: UUID, draft_id: UUID, *, created_after: datetime, for_update: bool = False
    ) -> ImportDraft | None:
        """An unexpired draft. `for_update` row-locks it, so two concurrent
        commits of one draft serialise: the second finds it deleted."""
        stmt = self._scoped(
            user_id, ImportDraft.id == draft_id, ImportDraft.created_at > created_after
        )
        if for_update:
            stmt = stmt.with_for_update()
        return self.session.exec(stmt).first()

    def delete_expired(self, *, created_before: datetime) -> None:
        """Every user's stale drafts — the lazy TTL sweep."""
        self.session.exec(delete(ImportDraft).where(ImportDraft.created_at <= created_before))
