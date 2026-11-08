import calendar
from collections import defaultdict
from datetime import UTC, date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlmodel import Session

from app.core.config import settings
from app.core.errors import UnprocessableError
from app.core.money import divide_centimes
from app.models.category import Category
from app.models.enums import CategoryType
from app.models.user import User
from app.repositories.accounts import AccountRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.schemas.budgets import (
    BudgetCategoryRead,
    BudgetMonthRead,
    EnvelopeHistoryRead,
    EnvelopeMonth,
)
from app.services import accounts as accounts_service


def parse_month(value: str) -> date:
    """`"2026-03"` -> `date(2026, 3, 1)` (`docs/api.md` §1: budget
    months are addressed as `YYYY-MM`)."""
    parts = value.split("-")
    if (
        len(parts) != 2
        or len(parts[0]) != 4
        or len(parts[1]) != 2
        or not all(p.isdigit() for p in parts)
    ):
        raise UnprocessableError(f"Invalid month: {value!r} (expected YYYY-MM).")
    year, month = int(parts[0]), int(parts[1])
    try:
        return date(year, month, 1)
    except ValueError as exc:
        raise UnprocessableError(f"Invalid month: {value!r} (expected YYYY-MM).") from exc


def month_of(moment: datetime, tz: str | None = None) -> date:
    """The budget month `moment` falls in, read in the instance's local
    timezone (`settings.timezone`) rather than UTC — a UTC reading puts
    `2026-08-01 00:30 Europe/Paris` in July, while the browser's month
    stepper (local time) is already showing August."""
    local = moment.astimezone(ZoneInfo(tz or settings.timezone))
    return date(local.year, local.month, 1)


def current_month() -> date:
    return month_of(datetime.now(UTC))


def month_end(month: date) -> date:
    _, last_day = calendar.monthrange(month.year, month.month)
    return date(month.year, month.month, last_day)


def _available(
    category: Category,
    month: date,
    allocations: dict[tuple[UUID, date], int],
    activity: dict[tuple[UUID, date], int],
) -> int:
    """`available(c, m)` per `docs/budget.md` §3.3. Rollover-off
    categories need only this month's own figures. Rollover-on categories
    need the full recurrence — but months with neither an allocation nor
    activity leave `available` unchanged (the `max(0, …)` clip, once
    applied, is idempotent), so folding forward only the months that
    actually have data (plus `month` itself, to apply the final clip) gives
    the same answer as walking every calendar month since the beginning."""
    if not category.rollover_enabled:
        return allocations.get((category.id, month), 0) + activity.get((category.id, month), 0)

    months = {m for (cid, m) in allocations if cid == category.id and m <= month}
    months |= {m for (cid, m) in activity if cid == category.id and m <= month}
    months.add(month)

    available = 0
    for m in sorted(months):
        available = max(0, available) + allocations.get((category.id, m), 0) + activity.get((category.id, m), 0)
    return available


#: The recurrence, for reads outside this module (DASH-7 budget performance)
#: that must agree with the budget screen month for month.
available_for_month = _available


def get_available_for_category(session: Session, user: User, category: Category, month: date) -> int:
    """Single-category convenience wrapper around `_available` — used by
    the goals service to derive progress (accumulated available) without
    pulling every expense category's data like `get_month` does."""
    budget_repo = BudgetRepository(session)
    allocations = budget_repo.allocations_up_to(user.id, [category.id], month)
    activity = budget_repo.activity_up_to(user.id, [category.id], month_end(month))
    return _available(category, month, allocations, activity)


def _get_expense_category(session: Session, user_id: UUID, category_id: UUID) -> Category:
    category = CategoryRepository(session).require(user_id, category_id)
    if category.type != CategoryType.EXPENSE:
        raise UnprocessableError("Only expense categories carry a budget allocation.")
    if category.exclude_from_budget:
        raise UnprocessableError("This category is excluded from the budget and cannot be assigned to.")
    return category


def build_category_rows(figures: list[tuple[Category, int, int, int]]) -> list[BudgetCategoryRead]:
    """Turn per-category `(category, assigned, activity, available)` figures
    into API rows, adding each group's subtree totals (`rollup_*` = own + Σ
    direct children — categories only nest two levels deep, so one pass
    suffices).

    The rollups are **derived display figures, never stored**: assigning to
    a child must not write anything onto its parent, or the parent's own
    allocation and the child's would both count in `Σ available` and the
    conservation identity (`docs/budget.md` §1) would double-
    count the money. Envelope math therefore keeps using the own figures;
    only the group header reads the rollup."""
    child_totals: dict[UUID, tuple[int, int, int]] = defaultdict(lambda: (0, 0, 0))
    for category, assigned, activity, available in figures:
        if category.parent_id is None:
            continue
        totals = child_totals[category.parent_id]
        child_totals[category.parent_id] = (
            totals[0] + assigned,
            totals[1] + activity,
            totals[2] + available,
        )

    rows: list[BudgetCategoryRead] = []
    for category, assigned, activity, available in figures:
        children = child_totals.get(category.id, (0, 0, 0))
        rows.append(
            BudgetCategoryRead(
                category_id=category.id,
                name=category.name,
                parent_id=category.parent_id,
                assigned=assigned,
                activity=activity,
                available=available,
                rollup_assigned=assigned + children[0],
                rollup_activity=activity + children[1],
                rollup_available=available + children[2],
                rollover_enabled=category.rollover_enabled,
            )
        )
    return rows


def get_month(session: Session, user: User, month: date) -> BudgetMonthRead:
    user_id = user.id
    # CAT-7: excluded categories are left out of the envelope figures entirely.
    # Their spending still moved the on-budget balances, so `ready_to_assign`
    # below — defined as the residual `balances − Σ available` — absorbs it,
    # exactly as it does income. The conservation identity is untouched.
    categories = CategoryRepository(session).list(
        user_id, category_type=CategoryType.EXPENSE, budgeted_only=True
    )

    budget_repo = BudgetRepository(session)
    category_ids = [c.id for c in categories]
    allocations = budget_repo.allocations_up_to(user_id, category_ids, month)
    activity = budget_repo.activity_up_to(user_id, category_ids, month_end(month))

    figures = [
        (
            category,
            allocations.get((category.id, month), 0),
            activity.get((category.id, month), 0),
            _available(category, month, allocations, activity),
        )
        for category in categories
    ]
    rows = build_category_rows(figures)
    # Month totals are sums of the *own* figures across every category —
    # never of the rollups, which would count each child twice.
    total_assigned = sum(f[1] for f in figures)
    total_activity = sum(f[2] for f in figures)
    total_available = sum(f[3] for f in figures)

    on_budget_accounts = AccountRepository(session).list(user_id, on_budget=True)
    account_balances = accounts_service.balances(
        session, user, on_budget_accounts, as_of=month_end(month)
    )
    on_budget_balance = sum(b["balance"] for b in account_balances.values())

    return BudgetMonthRead(
        month=month.strftime("%Y-%m"),
        ready_to_assign=on_budget_balance - total_available,
        total_assigned=total_assigned,
        total_activity=total_activity,
        total_available=total_available,
        categories=rows,
    )


def set_allocation(
    session: Session, user: User, month: date, category_id: UUID, assigned_amount: int
) -> BudgetMonthRead:
    _get_expense_category(session, user.id, category_id)
    BudgetRepository(session).upsert_allocation(user.id, category_id, month, assigned_amount)
    session.commit()
    return get_month(session, user, month)


def move_money(
    session: Session, user: User, month: date, from_category_id: UUID, to_category_id: UUID, amount: int
) -> BudgetMonthRead:
    if from_category_id == to_category_id:
        raise UnprocessableError("Cannot move money between the same envelope.")

    _get_expense_category(session, user.id, from_category_id)
    _get_expense_category(session, user.id, to_category_id)

    repo = BudgetRepository(session)
    from_current = repo.get_allocation(user.id, from_category_id, month)
    to_current = repo.get_allocation(user.id, to_category_id, month)
    from_assigned = from_current.assigned_amount if from_current else 0
    to_assigned = to_current.assigned_amount if to_current else 0

    repo.upsert_allocation(user.id, from_category_id, month, from_assigned - amount)
    repo.upsert_allocation(user.id, to_category_id, month, to_assigned + amount)
    session.commit()
    return get_month(session, user, month)


def _shift_month(month: date, offset: int) -> date:
    index = month.year * 12 + month.month - 1 + offset
    return date(index // 12, index % 12 + 1, 1)


def envelope_history(
    session: Session, user: User, category_id: UUID, month: date, *, months: int
) -> EnvelopeHistoryRead:
    """The `months` completed months before `month`, figure for figure what
    the budget screen showed for each — one read of the allocations and the
    activity, not one `get_month` per month."""
    category = _get_expense_category(session, user.id, category_id)
    window = [_shift_month(month, -n) for n in range(months, 0, -1)]
    budget_repo = BudgetRepository(session)
    allocations = budget_repo.allocations_up_to(user.id, [category.id], window[-1])
    activity = budget_repo.activity_up_to(user.id, [category.id], month_end(window[-1]))
    history = [
        EnvelopeMonth(
            month=m.strftime("%Y-%m"),
            assigned=allocations.get((category.id, m), 0),
            activity=activity.get((category.id, m), 0),
            available=_available(category, m, allocations, activity),
        )
        for m in window
    ]
    average = divide_centimes(sum(h.activity for h in history), len(history))
    return EnvelopeHistoryRead(
        category_id=category.id,
        month=month.strftime("%Y-%m"),
        history=history,
        average_activity=average,
        suggested_assigned=max(0, -average),
    )
