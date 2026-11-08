from uuid import UUID

from sqlmodel import Session

from app.core.errors import UnprocessableError
from app.models._util import utcnow
from app.models.category import Category
from app.models.enums import CategorySystemKind, CategoryType
from app.models.user import User
from app.repositories.categories import CategoryRepository
from app.repositories.goals import GoalRepository
from app.schemas.categories import CategoryCreate, CategoryUpdate

# CAT-4: a sensible default French category tree, seeded once per user on
# first setup and fully editable/archivable afterward. (group name, type,
# child names) — categories only ever nest two levels deep (group -> leaf).
_DEFAULT_CATEGORY_TREE: list[tuple[str, CategoryType, list[str]]] = [
    ("Revenus", CategoryType.INCOME, ["Salaire", "Revenus complémentaires"]),
    (
        "Logement",
        CategoryType.EXPENSE,
        ["Loyer / Crédit immobilier", "Électricité / Gaz", "Eau", "Internet / Téléphone"],
    ),
    ("Alimentation", CategoryType.EXPENSE, ["Courses", "Restaurants"]),
    (
        "Transport",
        CategoryType.EXPENSE,
        ["Carburant", "Transports en commun", "Entretien véhicule"],
    ),
    ("Santé", CategoryType.EXPENSE, ["Pharmacie", "Médecin / Mutuelle"]),
    ("Loisirs", CategoryType.EXPENSE, ["Sorties", "Abonnements", "Vacances"]),
    ("Achats", CategoryType.EXPENSE, ["Vêtements", "Équipement / Maison"]),
    ("Divers", CategoryType.EXPENSE, ["Autres dépenses"]),
]


def seed_default_categories(session: Session, user: User) -> None:
    """Only seeds if the user has no categories at all yet — never re-runs
    for an existing user, and never clobbers a tree the user already edited."""
    if CategoryRepository(session).list(user.id, include_archived=True):
        return

    for group_index, (group_name, group_type, children) in enumerate(_DEFAULT_CATEGORY_TREE):
        group = Category(user_id=user.id, name=group_name, type=group_type, sort_order=group_index)
        session.add(group)
        session.flush()  # need group.id to parent the children below
        for child_index, child_name in enumerate(children):
            session.add(
                Category(
                    user_id=user.id,
                    parent_id=group.id,
                    name=child_name,
                    type=group_type,
                    sort_order=child_index,
                )
            )


ADJUSTMENT_CATEGORY_NAME = "Ajustement de solde"


def get_or_create_adjustment_category(session: Session, user: User) -> Category:
    """ACC-6 — the one category Solde manages, created lazily on first use.
    Excluded from the budget by construction, so an adjustment's amount flows
    through Ready-to-Assign exactly like any excluded spend (the v2.0
    conservation proof covers it with no new case). Flushes, never commits:
    the caller's transaction owns it, so a failed adjustment leaves no
    orphan category behind."""
    repo = CategoryRepository(session)
    category = repo.get_system(user.id, CategorySystemKind.ADJUSTMENT)
    if category is not None:
        return category
    category = Category(
        user_id=user.id,
        name=ADJUSTMENT_CATEGORY_NAME,
        type=CategoryType.EXPENSE,
        exclude_from_budget=True,
        system_kind=CategorySystemKind.ADJUSTMENT.value,
        sort_order=9_999,
    )
    repo.add(category)
    session.flush()
    return category


def _guard_system_category(category: Category, updates: dict[str, object]) -> None:
    """A system category keeps the shape Solde relies on: it stays a
    top-level, budget-excluded category. Cosmetic edits (name, icon, colour,
    order) are the user's."""
    if category.system_kind is None:
        return
    if "parent_id" in updates and updates["parent_id"] is not None:
        raise UnprocessableError("A system category cannot be moved under a group.")
    if updates.get("exclude_from_budget") is False:
        raise UnprocessableError(
            "A system category is always excluded from the budget.",
            details={"field": "exclude_from_budget"},
        )
    if updates.get("is_archived"):
        raise UnprocessableError("A system category cannot be archived.")


def get_category(session: Session, user: User, category_id: UUID) -> Category:
    return CategoryRepository(session).require(user.id, category_id)


def list_categories(
    session: Session,
    user: User,
    *,
    category_type: CategoryType | None = None,
    include_archived: bool = False,
) -> list[Category]:
    return CategoryRepository(session).list(
        user.id, category_type=category_type, include_archived=include_archived
    )


# CAT-7. Exclusion deliberately does *not* cascade: a group whose children are
# still budgeted would vanish from the budget page while its children stayed,
# leaving them parented to a row that isn't there. Keeping the flag on leaves
# only makes the rule obvious instead of magical.
_EXCLUDED_PARENT_MESSAGE = (
    "A category excluded from the budget cannot have child categories — "
    "exclude the children individually instead."
)


def _validate_exclusion(
    session: Session, repo: CategoryRepository, user: User, category: Category
) -> None:
    """Guards for turning `exclude_from_budget` on."""
    if repo.has_children(user.id, category.id):
        raise UnprocessableError(_EXCLUDED_PARENT_MESSAGE)
    if GoalRepository(session).get_by_category(user.id, category.id) is not None:
        # A goal's progress *is* its envelope's accumulated available; excluding
        # the category would leave the goal reporting money that Ready-to-Assign
        # has already taken back.
        raise UnprocessableError(
            "This category is linked to a savings goal, so it cannot be excluded from the budget."
        )


def _validate_parent(
    repo: CategoryRepository, user: User, category: Category, parent_id: UUID
) -> None:
    if parent_id == category.id:
        raise UnprocessableError("A category cannot be its own parent.")
    parent = repo.require(user.id, parent_id, message="Parent category not found.")
    if parent.parent_id is not None:
        raise UnprocessableError(
            "Categories only nest two levels deep — the parent must be a top-level group."
        )
    if parent.type != category.type:
        raise UnprocessableError("A category must have the same type as its parent group.")
    if repo.has_children(user.id, category.id):
        raise UnprocessableError("A group with child categories cannot itself become a child.")
    if parent.exclude_from_budget:
        raise UnprocessableError(_EXCLUDED_PARENT_MESSAGE)


def create_category(session: Session, user: User, data: CategoryCreate) -> Category:
    repo = CategoryRepository(session)
    if data.parent_id is not None:
        parent = repo.require(user.id, data.parent_id, message="Parent category not found.")
        if parent.parent_id is not None:
            raise UnprocessableError(
                "Categories only nest two levels deep — the parent must be a top-level group."
            )
        if parent.type != data.type:
            raise UnprocessableError("A category must have the same type as its parent group.")
        if parent.exclude_from_budget:
            raise UnprocessableError(_EXCLUDED_PARENT_MESSAGE)

    category = Category(
        user_id=user.id,
        parent_id=data.parent_id,
        name=data.name,
        type=data.type,
        rollover_enabled=data.rollover_enabled,
        exclude_from_budget=data.exclude_from_budget,
        icon=data.icon,
        color=data.color,
        sort_order=data.sort_order,
    )
    repo.add(category)
    session.commit()
    session.refresh(category)
    return category


def update_category(
    session: Session, user: User, category_id: UUID, data: CategoryUpdate
) -> Category:
    repo = CategoryRepository(session)
    category = get_category(session, user, category_id)

    updates = data.model_dump(exclude_unset=True)
    _guard_system_category(category, updates)
    if "parent_id" in updates and updates["parent_id"] is not None:
        _validate_parent(repo, user, category, updates["parent_id"])
    if updates.get("exclude_from_budget") and not category.exclude_from_budget:
        _validate_exclusion(session, repo, user, category)

    for field, value in updates.items():
        setattr(category, field, value)
    category.updated_at = utcnow()
    repo.add(category)
    session.commit()
    session.refresh(category)
    return category


def merge_categories(
    session: Session, user: User, target_id: UUID, source_ids: list[UUID]
) -> tuple[Category, list[UUID], int]:
    """Fold `source_ids` into `target_id`, which survives: every transaction,
    split line, schedule, payee default and rule follows, each month's
    allocation adds into the target's, and the sources are deleted (nothing
    references them any more). Money is conserved by construction — Σ assigned
    and Σ activity are unchanged, and Ready-to-Assign is the residual of the
    identity."""
    repo = CategoryRepository(session)
    target = get_category(session, user, target_id)
    source_ids = list(dict.fromkeys(i for i in source_ids if i != target_id))
    if not source_ids:
        raise UnprocessableError("Pick at least one other category to merge.")
    sources = [get_category(session, user, i) for i in source_ids]
    goals = GoalRepository(session)
    for category in (target, *sources):
        if category.system_kind is not None:
            raise UnprocessableError("A system category cannot be merged.")
    for source in sources:
        if source.type != target.type:
            raise UnprocessableError("Only categories of the same type can be merged.")
        if source.exclude_from_budget != target.exclude_from_budget:
            raise UnprocessableError(
                "A budgeted and an excluded category cannot be merged — align them first."
            )
        if repo.has_children(user.id, source.id):
            raise UnprocessableError(
                f"{source.name!r} has subcategories; move them first.",
                details={"category_id": str(source.id)},
            )
        if goals.get_by_category(user.id, source.id) is not None:
            raise UnprocessableError(
                f"{source.name!r} carries a savings goal; delete or move it first.",
                details={"category_id": str(source.id)},
            )

    moved = repo.repoint(user.id, source_ids, target.id)
    session.flush()  # allocations moved before their old categories go
    for source in sources:
        session.delete(source)
    target.updated_at = utcnow()
    session.commit()
    session.refresh(target)
    return target, source_ids, moved


def reorder_categories(session: Session, user: User, ids: list[UUID]) -> list[Category]:
    categories = [get_category(session, user, i) for i in dict.fromkeys(ids)]
    for position, category in enumerate(categories):
        category.sort_order = position
        category.updated_at = utcnow()
    session.commit()
    return list_categories(session, user)
