from datetime import date as date_type
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.core.deps import CurrentUser, DbSession
from app.schemas.schedules import (
    RecurringSuggestionsRead,
    ScheduleCreate,
    ScheduleRead,
    ScheduleUpdate,
    UpcomingRead,
)
from app.schemas.transactions import TransactionRead
from app.services import detection
from app.services import schedules as schedules_service
from app.services import transactions as transactions_service

router = APIRouter(prefix="/schedules", tags=["schedules"])

_DEFAULT_HORIZON_DAYS = 30


class PostOccurrence(BaseModel):
    """Which occurrence to confirm. Omitted means the one currently due —
    what the confirm button on the bills view sends."""

    date: date_type | None = None


class SkipOccurrence(BaseModel):
    date: date_type


@router.get("", response_model=list[ScheduleRead])
def list_schedules(
    user: CurrentUser, session: DbSession, is_active: bool | None = Query(default=None)
) -> list[ScheduleRead]:
    return [
        schedules_service.to_read(s)
        for s in schedules_service.list_schedules(session, user, is_active=is_active)
    ]


@router.post("", response_model=ScheduleRead, status_code=201)
def create_schedule(body: ScheduleCreate, user: CurrentUser, session: DbSession) -> ScheduleRead:
    return schedules_service.to_read(schedules_service.create_schedule(session, user, body))


@router.get("/upcoming", response_model=UpcomingRead)
def upcoming(
    user: CurrentUser,
    session: DbSession,
    until: date_type | None = Query(default=None, description="inclusive; defaults to +30 days"),
) -> UpcomingRead:
    """REC-3 — what's due, when, and the projected balance impact. These
    occurrences are computed from the recurrence: nothing here is in the ledger
    until it is posted."""
    horizon = until or schedules_service.today() + timedelta(days=_DEFAULT_HORIZON_DAYS)
    return schedules_service.upcoming(session, user, until=horizon)


@router.get("/suggestions", response_model=RecurringSuggestionsRead)
def suggestions(
    user: CurrentUser,
    session: DbSession,
    lookback_months: int = Query(
        default=detection.DEFAULT_LOOKBACK_MONTHS, ge=1, le=detection.MAX_LOOKBACK_MONTHS
    ),
) -> RecurringSuggestionsRead:
    """REC-4 — recurring items found in history that have never been declared.

    Nothing is created here: each suggestion is a pre-filled `POST /schedules`
    body, so accepting one goes through the same validation as any schedule.
    """
    return schedules_service.suggest_recurring(session, user, lookback_months=lookback_months)


@router.post("/suggestions/{signature}/dismiss", status_code=204)
def dismiss_suggestion(signature: str, user: CurrentUser, session: DbSession) -> None:
    """Stop suggesting this one. Idempotent, and reversible via `DELETE` —
    detection re-derives the same groups on every call, so without this the
    answer "no" would have nowhere to live."""
    schedules_service.dismiss_suggestion(session, user, signature)


@router.delete("/suggestions/{signature}/dismiss", status_code=204)
def restore_suggestion(signature: str, user: CurrentUser, session: DbSession) -> None:
    """Undo a dismissal — the "Annuler" offered right after one."""
    schedules_service.restore_suggestion(session, user, signature)


# `{schedule_id}` routes come last so they can't shadow `/upcoming`.
@router.get("/{schedule_id}", response_model=ScheduleRead)
def get_schedule(schedule_id: UUID, user: CurrentUser, session: DbSession) -> ScheduleRead:
    return schedules_service.to_read(schedules_service.get_schedule(session, user, schedule_id))


@router.patch("/{schedule_id}", response_model=ScheduleRead)
def update_schedule(
    schedule_id: UUID, body: ScheduleUpdate, user: CurrentUser, session: DbSession
) -> ScheduleRead:
    return schedules_service.to_read(
        schedules_service.update_schedule(session, user, schedule_id, body)
    )


@router.delete("/{schedule_id}", status_code=204)
def delete_schedule(schedule_id: UUID, user: CurrentUser, session: DbSession) -> None:
    schedules_service.delete_schedule(session, user, schedule_id)


@router.post("/{schedule_id}/post", response_model=TransactionRead, status_code=201)
def post_occurrence(
    schedule_id: UUID, user: CurrentUser, session: DbSession, body: PostOccurrence | None = None
) -> TransactionRead:
    """REC-2 — confirm a due occurrence into the ledger. Idempotent on
    `(schedule_id, date)`: a second attempt returns `409`, never a duplicate."""
    transaction = schedules_service.post_occurrence(
        session, user, schedule_id, occurrence_date=body.date if body else None
    )
    return transactions_service.to_reads(session, [transaction])[0]


@router.post("/{schedule_id}/skips", response_model=ScheduleRead)
def skip_occurrence(
    schedule_id: UUID, body: SkipOccurrence, user: CurrentUser, session: DbSession
) -> ScheduleRead:
    """REC-6 — set one outstanding occurrence aside (e.g. the import already
    brought it in). Idempotent; a posted occurrence is refused (`422`)."""
    return schedules_service.to_read(
        schedules_service.skip_occurrence(session, user, schedule_id, body.date)
    )


@router.delete("/{schedule_id}/skips/{occurrence_date}", response_model=ScheduleRead)
def restore_occurrence(
    schedule_id: UUID, occurrence_date: date_type, user: CurrentUser, session: DbSession
) -> ScheduleRead:
    """Undo a skip. Idempotent."""
    return schedules_service.to_read(
        schedules_service.restore_occurrence(session, user, schedule_id, occurrence_date)
    )
