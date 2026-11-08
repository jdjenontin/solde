from datetime import datetime
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert

from app.models.notification import Notification
from app.repositories.base import ScopedRepository


class NotificationRepository(ScopedRepository[Notification]):
    model = Notification
    label = "Notification"
    default_order = (Notification.created_at.desc(),)

    def list_visible(self, user_id: UUID, *, unread_only: bool = False) -> list[Notification]:
        where = [Notification.dismissed_at.is_(None)]
        if unread_only:
            where.append(Notification.read_at.is_(None))
        return self.all(user_id, *where)

    def insert_missing(self, rows: list[Notification]) -> None:
        """Add the signals not yet recorded; an existing `(kind, subject_key,
        period)` — read, dismissed or not — is left alone, which is what makes
        a refresh idempotent and a dismissal permanent."""
        if not rows:
            return
        self.session.exec(
            insert(Notification)
            .values([r.model_dump() for r in rows])
            .on_conflict_do_nothing(constraint="uq_notifications_user_key")
        )

    def mark_all_read(self, user_id: UUID, at: datetime) -> None:
        self.session.exec(
            update(Notification)
            .where(Notification.user_id == user_id, Notification.read_at.is_(None))
            .values(read_at=at)
        )

    def dismissed_subjects(self, user_id: UUID, kinds: set[str]) -> set[str]:
        return {
            n.subject_key
            for n in self.all(
                user_id, Notification.dismissed_at.is_not(None), Notification.kind.in_(kinds)
            )
        }
