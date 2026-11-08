from uuid import UUID

from pydantic import BaseModel

from app.models.enums import AccountType, CategoryType
from app.schemas.transactions import TransactionRead


class SearchCategory(BaseModel):
    id: UUID
    name: str
    type: CategoryType
    parent_id: UUID | None


class SearchAccount(BaseModel):
    id: UUID
    name: str
    type: AccountType


class SearchPayee(BaseModel):
    id: UUID
    name: str


class SearchRead(BaseModel):
    """The ⌘K palette: a few of each, best first. Reports and pages are the
    client's own static list."""

    q: str
    categories: list[SearchCategory]
    accounts: list[SearchAccount]
    payees: list[SearchPayee]
    transactions: list[TransactionRead]
