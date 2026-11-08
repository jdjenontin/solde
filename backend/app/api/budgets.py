from uuid import UUID

from fastapi import APIRouter, Query

from app.core.deps import CurrentUser, DbSession
from app.schemas.budgets import (
    AllocationSet,
    BudgetMonthRead,
    BudgetMoveRequest,
    EnvelopeHistoryRead,
)
from app.services import budgets as budgets_service

router = APIRouter(prefix="/budget", tags=["budget"])


@router.get("/{month}", response_model=BudgetMonthRead)
def get_budget_month(
    month: str,
    user: CurrentUser,
    session: DbSession,
) -> BudgetMonthRead:
    parsed_month = budgets_service.parse_month(month)
    return budgets_service.get_month(session, user, parsed_month)


@router.put("/{month}/categories/{category_id}", response_model=BudgetMonthRead)
def set_allocation(
    month: str,
    category_id: UUID,
    body: AllocationSet,
    user: CurrentUser,
    session: DbSession,
) -> BudgetMonthRead:
    parsed_month = budgets_service.parse_month(month)
    return budgets_service.set_allocation(
        session, user, parsed_month, category_id, body.assigned_amount
    )


@router.get(
    "/{month}/categories/{category_id}/history", response_model=EnvelopeHistoryRead
)
def envelope_history(
    month: str,
    category_id: UUID,
    user: CurrentUser,
    session: DbSession,
    months: int = Query(default=6, ge=1, le=36),
) -> EnvelopeHistoryRead:
    """The envelope panel: the `months` completed months before `{month}`,
    their average spending and the suggested assignment."""
    return budgets_service.envelope_history(
        session, user, category_id, budgets_service.parse_month(month), months=months
    )


@router.post("/{month}/move", response_model=BudgetMonthRead)
def move_money(
    month: str,
    body: BudgetMoveRequest,
    user: CurrentUser,
    session: DbSession,
) -> BudgetMonthRead:
    parsed_month = budgets_service.parse_month(month)
    return budgets_service.move_money(
        session, user, parsed_month, body.from_category_id, body.to_category_id, body.amount
    )
