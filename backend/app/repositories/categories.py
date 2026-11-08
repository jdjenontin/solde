from uuid import UUID

from sqlalchemy import select, update

from app.models._util import utcnow
from app.models.category import Category, CategoryAllocation
from app.models.enums import CategorySystemKind, CategoryType
from app.models.payee import Payee
from app.models.rule import Rule
from app.models.scheduled import ScheduledTransaction
from app.models.transaction import Transaction, TransactionSplit
from app.repositories.base import ScopedRepository


class CategoryRepository(ScopedRepository[Category]):
    model = Category
    label = "Category"
    default_order = (Category.sort_order, Category.name)

    def list(
        self,
        user_id: UUID,
        *,
        category_type: CategoryType | None = None,
        include_archived: bool = False,
        budgeted_only: bool = False,
    ) -> list[Category]:
        where = []
        if category_type is not None:
            where.append(Category.type == category_type)
        if not include_archived:
            where.append(Category.is_archived.is_(False))
        if budgeted_only:
            # CAT-7: the budget engine's view — excluded categories are not
            # envelopes at all.
            where.append(Category.exclude_from_budget.is_(False))
        return self.all(user_id, *where)

    def get_system(self, user_id: UUID, kind: CategorySystemKind) -> Category | None:
        return self.first(user_id, Category.system_kind == kind.value)

    def has_children(self, user_id: UUID, category_id: UUID) -> bool:
        return self.first(user_id, Category.parent_id == category_id) is not None

    def repoint(self, user_id: UUID, source_ids: list[UUID], target_id: UUID) -> int:
        """Move everything filed under `source_ids` onto `target_id` — ledger
        rows, split lines, schedules, payee defaults, rule actions — and fold
        each month's allocation into the target's. Returns how many ledger
        rows moved. Bulk UPDATEs: callers commit right after and don't read
        the loaded objects back."""
        moved = self.session.exec(
            update(Transaction)
            .where(Transaction.user_id == user_id, Transaction.category_id.in_(source_ids))
            .values(category_id=target_id, updated_at=utcnow())
            .execution_options(synchronize_session=False)
        ).rowcount
        mine = select(Transaction.id).where(Transaction.user_id == user_id)
        moved += self.session.exec(
            update(TransactionSplit)
            .where(
                TransactionSplit.category_id.in_(source_ids),
                TransactionSplit.transaction_id.in_(mine),
            )
            .values(category_id=target_id)
            .execution_options(synchronize_session=False)
        ).rowcount
        for model in (ScheduledTransaction, Payee):
            column = model.category_id if model is ScheduledTransaction else model.default_category_id
            self.session.exec(
                update(model)
                .where(model.user_id == user_id, column.in_(source_ids))
                .values({column.key: target_id})
                .execution_options(synchronize_session=False)
            )

        sources = {str(i) for i in source_ids}
        for rule in self.session.exec(select(Rule).where(Rule.user_id == user_id)).scalars():
            if rule.actions.get("set_category_id") in sources:
                rule.actions = {**rule.actions, "set_category_id": str(target_id)}
                self.session.add(rule)

        allocations = list(
            self.session.exec(
                select(CategoryAllocation).where(
                    CategoryAllocation.user_id == user_id,
                    CategoryAllocation.category_id.in_([target_id, *source_ids]),
                )
            ).scalars()
        )
        kept = {a.month: a for a in allocations if a.category_id == target_id}
        for allocation in allocations:
            if allocation.category_id == target_id:
                continue
            into = kept.get(allocation.month)
            if into is None:  # the target had nothing that month: take it over
                allocation.category_id = target_id
                kept[allocation.month] = allocation
            else:
                into.assigned_amount += allocation.assigned_amount
                into.updated_at = utcnow()
                self.session.delete(allocation)
        return moved
