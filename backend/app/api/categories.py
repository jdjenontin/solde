from uuid import UUID

from fastapi import APIRouter, Query

from app.core.deps import CurrentUser, DbSession
from app.models.enums import CategoryType
from app.schemas.categories import (
    CategoryCreate,
    CategoryMerge,
    CategoryMergeResult,
    CategoryRead,
    CategoryReorder,
    CategoryUpdate,
)
from app.services import categories as categories_service

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("", response_model=list[CategoryRead])
def list_categories(
    user: CurrentUser,
    session: DbSession,
    type_: CategoryType | None = Query(default=None, alias="type"),
    include_archived: bool = Query(default=False),
) -> list[CategoryRead]:
    categories = categories_service.list_categories(
        session, user, category_type=type_, include_archived=include_archived
    )
    return [CategoryRead.model_validate(c, from_attributes=True) for c in categories]


@router.post("", response_model=CategoryRead, status_code=201)
def create_category(
    body: CategoryCreate,
    user: CurrentUser,
    session: DbSession,
) -> CategoryRead:
    category = categories_service.create_category(session, user, body)
    return CategoryRead.model_validate(category, from_attributes=True)


@router.post("/reorder", response_model=list[CategoryRead])
def reorder_categories(
    body: CategoryReorder, user: CurrentUser, session: DbSession
) -> list[CategoryRead]:
    """CAT-5 drag-and-drop: `sort_order` = position in `ids`."""
    categories = categories_service.reorder_categories(session, user, body.ids)
    return [CategoryRead.model_validate(c, from_attributes=True) for c in categories]


@router.patch("/{category_id}", response_model=CategoryRead)
def update_category(
    category_id: UUID,
    body: CategoryUpdate,
    user: CurrentUser,
    session: DbSession,
) -> CategoryRead:
    category = categories_service.update_category(session, user, category_id, body)
    return CategoryRead.model_validate(category, from_attributes=True)


@router.post("/{category_id}/merge", response_model=CategoryMergeResult)
def merge_categories(
    category_id: UUID, body: CategoryMerge, user: CurrentUser, session: DbSession
) -> CategoryMergeResult:
    """Fold `source_category_ids` into `{category_id}`, which survives."""
    category, merged, moved = categories_service.merge_categories(
        session, user, category_id, body.source_category_ids
    )
    return CategoryMergeResult(
        category=CategoryRead.model_validate(category, from_attributes=True),
        merged_category_ids=merged,
        transactions_moved=moved,
    )
