from uuid import UUID

from app.models.goal import SavingsGoal
from app.repositories.base import ScopedRepository


class GoalRepository(ScopedRepository[SavingsGoal]):
    model = SavingsGoal
    label = "Goal"
    default_order = (SavingsGoal.created_at,)

    def get_by_category(self, user_id: UUID, category_id: UUID) -> SavingsGoal | None:
        return self.first(user_id, SavingsGoal.category_id == category_id)

    def list(self, user_id: UUID) -> list[SavingsGoal]:
        return self.all(user_id)
