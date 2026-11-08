from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class PayeeCreate(BaseModel):
    name: str = Field(min_length=1)
    default_category_id: UUID | None = None


class PayeeUpdate(BaseModel):
    name: str | None = None
    default_category_id: UUID | None = None


class PayeeRead(BaseModel):
    id: UUID
    name: str
    default_category_id: UUID | None
    #: Ledger rows on this payee, and the date of the latest.
    transaction_count: int = 0
    last_used: date | None = None
    created_at: datetime
    updated_at: datetime


class PayeeMerge(BaseModel):
    source_payee_ids: list[UUID] = Field(min_length=1)


class PayeeMergeResult(BaseModel):
    payee: PayeeRead
    merged_payee_ids: list[UUID]
    transactions_repointed: int


class PayeeAliasCreate(BaseModel):
    """RULE-3. `pattern` is normalised server-side (uppercased, accents and
    digit runs stripped) before it is stored, because that is the form the
    incoming bank description is matched in."""

    pattern: str = Field(min_length=1)
    match_type: Literal["CONTAINS", "EXACT"] = "CONTAINS"


class PayeeAliasRead(BaseModel):
    id: UUID
    payee_id: UUID
    pattern: str
    match_type: str
    #: MANUAL (typed in), MERGE (a merged-away payee's name), IMPORT (learned
    #: from a payee correction in an import preview).
    source: str
    created_at: datetime
