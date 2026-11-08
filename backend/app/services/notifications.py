"""NOTIF-1 — in-app notifications, composed from the reads that already exist.

A notification's figures are the report's figures (the insight, the upcoming
occurrence, the goal's progress), so the badge can never contradict the screen
it links to. Generation is idempotent: `insert_missing` skips any `(kind,
subject_key, period)` already recorded, so refreshing twice a day — from the
background sweep and from `GET /notifications` — yields one card, and a
dismissed one never comes back.
"""

from datetime import date, timedelta
from uuid import UUID

from sqlmodel import Session

from app.core.errors import NotFoundError
from app.models._util import utcnow
from app.models.enums import GoalStatus
from app.models.notification import Notification
from app.models.user import User
from app.repositories.notifications import NotificationRepository
from app.schemas.notifications import (
    NotificationKind,
    NotificationPreferences,
    NotificationRead,
    NotificationsRead,
)
from app.schemas.reports import InsightRead
from app.services import goals as goals_service
from app.services import insights as insights_service
from app.services import schedules as schedules_service

#: The period of a "once ever" signal: a detected recurrence, a reached goal.
_ONCE = date(2000, 1, 1)


def preferences(user: User) -> NotificationPreferences:
    return NotificationPreferences.model_validate(user.notification_preferences or {})


def set_preferences(
    session: Session, user: User, prefs: NotificationPreferences
) -> NotificationPreferences:
    user.notification_preferences = prefs.model_dump(mode="json")
    session.add(user)
    session.commit()
    return prefs


def _from_insight(user: User, insight: InsightRead, today: date) -> Notification:
    kind = NotificationKind(insight.kind.value)
    return Notification(
        user_id=user.id,
        kind=kind.value,
        subject_key=insight.id,
        period=_ONCE if kind is NotificationKind.NEW_RECURRING else today.replace(day=1),
        payload=insight.model_dump(mode="json"),
    )


def _signals(session: Session, user: User, today: date) -> list[Notification]:
    prefs = preferences(user)
    signals: list[Notification] = []

    def add(kind: NotificationKind, subject_key: str, period: date, payload: dict) -> None:
        signals.append(
            Notification(
                user_id=user.id,
                kind=kind.value,
                subject_key=subject_key,
                period=period,
                payload=payload,
            )
        )

    for insight in insights_service.feed(session, user, as_of=today).insights:
        signals.append(_from_insight(user, insight, today))

    horizon = today + timedelta(days=prefs.bill_due_days)
    for occurrence in schedules_service.upcoming(session, user, until=horizon).occurrences:
        # Auto-posted ones need no attention; posted and skipped ones are settled.
        if occurrence.auto_post or occurrence.is_posted or occurrence.is_skipped:
            continue
        add(
            NotificationKind.BILL_DUE,
            f"bill:{occurrence.schedule_id}:{occurrence.date.isoformat()}",
            occurrence.date,
            occurrence.model_dump(mode="json"),
        )

    for goal in goals_service.list_goals(session, user):
        if goal.status is GoalStatus.ACTIVE and 0 < goal.target_amount <= goal.progress:
            add(
                NotificationKind.GOAL_REACHED,
                f"goal:{goal.id}",
                _ONCE,
                goal.model_dump(mode="json"),
            )
    return [s for s in signals if s.kind not in prefs.disabled_kinds]


def refresh(session: Session, user: User, *, today: date | None = None) -> None:
    NotificationRepository(session).insert_missing(
        _signals(session, user, today or schedules_service.today())
    )
    session.commit()


def list_notifications(session: Session, user: User, *, unread_only: bool) -> NotificationsRead:
    """Refreshes first: an instance that was scaled to zero has no sweep to
    rely on, and the bell is the one place that must be current."""
    refresh(session, user)
    repo = NotificationRepository(session)
    visible = repo.list_visible(user.id)
    return NotificationsRead(
        unread_count=sum(1 for n in visible if n.read_at is None),
        notifications=[
            NotificationRead.model_validate(n, from_attributes=True)
            for n in visible
            if not unread_only or n.read_at is None
        ],
    )


def mark_read(session: Session, user: User, notification_id: UUID) -> None:
    notification = NotificationRepository(session).require(user.id, notification_id)
    notification.read_at = notification.read_at or utcnow()
    session.commit()


def mark_all_read(session: Session, user: User) -> None:
    NotificationRepository(session).mark_all_read(user.id, utcnow())
    session.commit()


def dismiss(session: Session, user: User, notification_id: UUID) -> None:
    notification = NotificationRepository(session).require(user.id, notification_id)
    notification.dismissed_at = notification.dismissed_at or utcnow()
    session.commit()


def dismiss_insight(session: Session, user: User, insight_id: str) -> None:
    """The insight card's "Ignorer": dismiss the notification that insight
    is — recording it first if no refresh has yet — so the card and the bell
    agree and neither shows it again."""
    today = schedules_service.today()
    insight = next(
        (
            i
            for i in insights_service.feed(session, user, as_of=today).insights
            if i.id == insight_id
        ),
        None,
    )
    if insight is None:
        raise NotFoundError("Insight not found.")
    repo = NotificationRepository(session)
    repo.insert_missing([_from_insight(user, insight, today)])
    for notification in repo.all(user.id, Notification.subject_key == insight_id):
        notification.dismissed_at = notification.dismissed_at or utcnow()
    session.commit()
