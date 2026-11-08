from uuid import UUID

from sqlalchemy import func

from app.models.rule import PayeeAlias, Rule
from app.repositories.base import ScopedRepository


class RuleRepository(ScopedRepository[Rule]):
    model = Rule
    label = "Rule"
    # Evaluation order, always: `priority` ascending, then `created_at` so two
    # rules sharing a priority still resolve deterministically (the first match
    # wins, so an unstable order would make imports non-reproducible).
    default_order = (Rule.priority, Rule.created_at)

    def list(self, user_id: UUID, *, active_only: bool = False) -> list[Rule]:
        return self.all(user_id, *([Rule.is_active.is_(True)] if active_only else []))


class PayeeAliasRepository(ScopedRepository[PayeeAlias]):
    model = PayeeAlias
    label = "Alias"
    # Longest pattern first: "CARREFOUR CITY" must win over "CARREFOUR" when
    # both would match, otherwise the more specific alias is dead code. Ties
    # break on the pattern itself so the order is deterministic.
    default_order = (func.length(PayeeAlias.pattern).desc(), PayeeAlias.pattern)

    def list(self, user_id: UUID, *, payee_id: UUID | None = None) -> list[PayeeAlias]:
        return self.all(user_id, *([PayeeAlias.payee_id == payee_id] if payee_id else []))

    def get_by_pattern(self, user_id: UUID, pattern: str) -> PayeeAlias | None:
        return self.first(user_id, PayeeAlias.pattern == pattern)

    def repoint(self, user_id: UUID, source_ids: list[UUID], target_id: UUID) -> int:
        """Move aliases from merged-away payees onto the survivor. Patterns are
        unique per user and only `payee_id` changes, so this can't collide."""
        if not source_ids:
            return 0
        aliases = self.all(user_id, PayeeAlias.payee_id.in_(source_ids))
        for alias in aliases:
            alias.payee_id = target_id
            self.session.add(alias)
        return len(aliases)
