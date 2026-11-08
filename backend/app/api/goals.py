from uuid import UUID

from fastapi import APIRouter

from app.core.deps import CurrentUser, DbSession
from app.schemas.goals import GoalCreate, GoalRead, GoalUpdate
from app.services import goals as goals_service

router = APIRouter(prefix="/goals", tags=["goals"])


@router.get("", response_model=list[GoalRead])
def list_goals(user: CurrentUser, session: DbSession) -> list[GoalRead]:
    return goals_service.list_goals(session, user)


@router.post("", response_model=GoalRead, status_code=201)
def create_goal(body: GoalCreate, user: CurrentUser, session: DbSession) -> GoalRead:
    return goals_service.create_goal(session, user, body)


@router.get("/{goal_id}", response_model=GoalRead)
def get_goal(goal_id: UUID, user: CurrentUser, session: DbSession) -> GoalRead:
    return goals_service.get_goal(session, user, goal_id)


@router.patch("/{goal_id}", response_model=GoalRead)
def update_goal(
    goal_id: UUID,
    body: GoalUpdate,
    user: CurrentUser,
    session: DbSession,
) -> GoalRead:
    return goals_service.update_goal(session, user, goal_id, body)


@router.delete("/{goal_id}", status_code=204)
def delete_goal(goal_id: UUID, user: CurrentUser, session: DbSession) -> None:
    goals_service.delete_goal(session, user, goal_id)
