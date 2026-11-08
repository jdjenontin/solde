from uuid import UUID

from fastapi import APIRouter, Query

from app.core.deps import CurrentUser, DbSession
from app.schemas.notifications import NotificationPreferences, NotificationsRead
from app.services import notifications as notifications_service

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationsRead)
def list_notifications(
    user: CurrentUser, session: DbSession, unread: bool = Query(default=False)
) -> NotificationsRead:
    """NOTIF-1 — newest first, never the dismissed ones. Refreshes from the
    reports first, so it is current even on an instance that just woke up."""
    return notifications_service.list_notifications(session, user, unread_only=unread)


@router.post("/read-all", status_code=204)
def mark_all_read(user: CurrentUser, session: DbSession) -> None:
    notifications_service.mark_all_read(session, user)


@router.get("/preferences", response_model=NotificationPreferences)
def get_preferences(user: CurrentUser) -> NotificationPreferences:
    return notifications_service.preferences(user)


@router.put("/preferences", response_model=NotificationPreferences)
def set_preferences(
    body: NotificationPreferences, user: CurrentUser, session: DbSession
) -> NotificationPreferences:
    return notifications_service.set_preferences(session, user, body)


@router.post("/{notification_id}/read", status_code=204)
def mark_read(notification_id: UUID, user: CurrentUser, session: DbSession) -> None:
    notifications_service.mark_read(session, user, notification_id)


@router.post("/{notification_id}/dismiss", status_code=204)
def dismiss(notification_id: UUID, user: CurrentUser, session: DbSession) -> None:
    """Permanent for that `(kind, subject, period)`: it is never regenerated."""
    notifications_service.dismiss(session, user, notification_id)
