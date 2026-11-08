from uuid import UUID

from sqlmodel import Session

from app.core.errors import ConflictError, UnprocessableError
from app.models._util import utcnow
from app.models.category import Category
from app.models.enums import CategoryType
from app.models.goal import SavingsGoal
from app.models.user import User
from app.repositories.categories import CategoryRepository
from app.repositories.goals import GoalRepository
from app.schemas.goals import GoalCreate, GoalRead, GoalUpdate
from app.services.budgets import current_month, get_available_for_category


def _to_read(session: Session, user: User, goal: SavingsGoal, category: Category) -> GoalRead:
    # Doc §4/§3.5: progress is the category's *accumulated* available,
    # evaluated at the current month (the recurrence already folds in every
    # prior month for a rollover-enabled category).
    progress = get_available_for_category(session, user, category, current_month())
    percent = round((progress / goal.target_amount) * 100, 1) if goal.target_amount else 0.0
    return GoalRead(
        id=goal.id,
        name=category.name,
        category_id=category.id,
        target_amount=goal.target_amount,
        target_date=goal.target_date,
        status=goal.status,
        progress=progress,
        percent=percent,
        created_at=goal.created_at,
        updated_at=goal.updated_at,
    )


def create_goal(session: Session, user: User, data: GoalCreate) -> GoalRead:
    category_repo = CategoryRepository(session)
    goal_repo = GoalRepository(session)

    if data.category_id is not None:
        category = category_repo.require(user.id, data.category_id)
        if category.type != CategoryType.EXPENSE:
            raise UnprocessableError("A goal must link an expense category.")
        if category.is_archived:
            raise UnprocessableError("Cannot link a goal to an archived category.")
        if category.exclude_from_budget:
            # CAT-7: progress is the envelope's accumulated available, and an
            # excluded category has no envelope.
            raise UnprocessableError(
                "Cannot link a goal to a category excluded from the budget."
            )
        if goal_repo.get_by_category(user.id, category.id) is not None:
            raise ConflictError("This category is already linked to a goal.")
    else:
        # Doc §9: "creates one" — always a standalone, top-level envelope;
        # nesting it under a group is an edit away via the Categories page.
        category = Category(user_id=user.id, name=data.name, type=CategoryType.EXPENSE)
        category_repo.add(category)
        session.flush()  # need category.id before the SavingsGoal row below

    # A goal's progress is its category's *accumulated* available — that
    # only means anything if unspent money carries forward, so a goal
    # always implies rollover, whether the category is new or reused.
    if not category.rollover_enabled:
        category.rollover_enabled = True
        category.updated_at = utcnow()
        category_repo.add(category)

    goal = SavingsGoal(
        user_id=user.id,
        category_id=category.id,
        target_amount=data.target_amount,
        target_date=data.target_date,
    )
    goal_repo.add(goal)
    session.commit()
    session.refresh(goal)
    session.refresh(category)
    return _to_read(session, user, goal, category)


def _get_goal_and_category(session: Session, user: User, goal_id: UUID) -> tuple[SavingsGoal, Category]:
    goal = GoalRepository(session).require(user.id, goal_id)
    category = CategoryRepository(session).get(user.id, goal.category_id)
    return goal, category


def get_goal(session: Session, user: User, goal_id: UUID) -> GoalRead:
    goal, category = _get_goal_and_category(session, user, goal_id)
    return _to_read(session, user, goal, category)


def list_goals(session: Session, user: User) -> list[GoalRead]:
    goals = GoalRepository(session).list(user.id)
    category_repo = CategoryRepository(session)
    return [_to_read(session, user, goal, category_repo.get(user.id, goal.category_id)) for goal in goals]


def update_goal(session: Session, user: User, goal_id: UUID, data: GoalUpdate) -> GoalRead:
    goal, category = _get_goal_and_category(session, user, goal_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(goal, field, value)
    goal.updated_at = utcnow()
    GoalRepository(session).add(goal)
    session.commit()
    session.refresh(goal)
    return _to_read(session, user, goal, category)


def delete_goal(session: Session, user: User, goal_id: UUID) -> None:
    goal, _category = _get_goal_and_category(session, user, goal_id)
    GoalRepository(session).delete(goal)
    session.commit()
