from uuid import UUID

from app.models.saved_search import SavedSearch
from app.repositories.base import ScopedRepository


class SavedSearchRepository(ScopedRepository[SavedSearch]):
    model = SavedSearch
    label = "Saved search"
    default_order = (SavedSearch.sort_order, SavedSearch.name)

    def get_by_name(self, user_id: UUID, name: str) -> SavedSearch | None:
        return self.first(user_id, SavedSearch.name == name)
