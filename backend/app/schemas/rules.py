"""RULE-1/2 — the rule DSL, and the validation that keeps the JSONB honest.

The columns are `jsonb`, so the database will store anything. These models are
the actual schema: a rule that can't be expressed here can't be saved, which
means the matcher never has to defend itself against a malformed condition at
import time.
"""

import re
from datetime import date, datetime
from enum import Enum
from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.schemas.transactions import TransactionRead


class RuleField(str, Enum):
    PAYEE = "PAYEE"
    DESCRIPTION = "DESCRIPTION"
    AMOUNT = "AMOUNT"


class RuleOperator(str, Enum):
    CONTAINS = "CONTAINS"
    EQUALS = "EQUALS"
    REGEX = "REGEX"
    RANGE = "RANGE"


_TEXT_FIELDS = {RuleField.PAYEE, RuleField.DESCRIPTION}
_TEXT_OPERATORS = {RuleOperator.CONTAINS, RuleOperator.EQUALS, RuleOperator.REGEX}
_AMOUNT_OPERATORS = {RuleOperator.EQUALS, RuleOperator.RANGE}

# A user-supplied regex runs against every row of every import. At 5–10 trusted
# users a catastrophic-backtracking pattern is a foot-gun, not an attack, but
# the length cap keeps the foot-gun small; Python's `re` offers no timeout.
MAX_PATTERN_LENGTH = 200


class RuleCondition(BaseModel):
    """One test. Conditions on a rule are ANDed.

    Text matching runs against the **normalised** description (uppercase,
    accents stripped, digit runs and dates dropped — the same form dedup and
    payee candidates use), so `LECLERC` matches `CB LECLERC 4412 LYON` and a
    user never has to think about accents or card numbers.
    """

    field: RuleField
    op: RuleOperator
    #: Text for PAYEE/DESCRIPTION, or the exact centime amount for AMOUNT+EQUALS.
    value: str | int | None = None
    #: AMOUNT+RANGE only, inclusive, signed centimes.
    amount_min: int | None = None
    amount_max: int | None = None

    @model_validator(mode="after")
    def _check_shape(self) -> Self:
        if self.field in _TEXT_FIELDS:
            if self.op not in _TEXT_OPERATORS:
                raise ValueError(f"{self.op.value} is not valid for {self.field.value}.")
            if not isinstance(self.value, str) or not self.value.strip():
                raise ValueError(f"{self.field.value} requires a non-empty text value.")
            if len(self.value) > MAX_PATTERN_LENGTH:
                raise ValueError(f"Pattern is too long (max {MAX_PATTERN_LENGTH} characters).")
            if self.op is RuleOperator.REGEX:
                # Compile now: a broken regex saved today would otherwise blow
                # up mid-import, on a file the user can't easily re-run.
                try:
                    re.compile(self.value)
                except re.error as exc:
                    raise ValueError(f"Invalid regular expression: {exc}") from exc
            return self

        if self.op not in _AMOUNT_OPERATORS:
            raise ValueError(f"{self.op.value} is not valid for AMOUNT.")
        if self.op is RuleOperator.EQUALS:
            if not isinstance(self.value, int):
                raise ValueError("AMOUNT + EQUALS requires an integer amount in centimes.")
            return self

        if self.amount_min is None and self.amount_max is None:
            raise ValueError("AMOUNT + RANGE requires amount_min and/or amount_max.")
        if (
            self.amount_min is not None
            and self.amount_max is not None
            and self.amount_min > self.amount_max
        ):
            raise ValueError("amount_min must not be greater than amount_max.")
        return self


class RuleActions(BaseModel):
    """What a matching rule does. Every field is optional, but a rule that does
    nothing is rejected — it would silently swallow the rows it matches, since
    the first matching rule wins."""

    set_category_id: UUID | None = None
    add_tag_ids: list[UUID] = Field(default_factory=list)
    set_payee_id: UUID | None = None
    #: Import only: skip the row entirely instead of creating a transaction.
    #: A no-op on manual entry and on a retroactive run, which never delete.
    exclude: bool = False

    @model_validator(mode="after")
    def _at_least_one(self) -> Self:
        if (
            self.set_category_id is None
            and not self.add_tag_ids
            and self.set_payee_id is None
            and not self.exclude
        ):
            raise ValueError("A rule must do something: set a category, tags, a payee, or exclude.")
        return self


class RuleCreate(BaseModel):
    name: str | None = None
    priority: int = 0
    is_active: bool = True
    conditions: list[RuleCondition] = Field(min_length=1)
    actions: RuleActions


class RuleUpdate(BaseModel):
    """PATCH semantics. `conditions`/`actions`, when present, replace wholesale
    — a partial merge into a nested DSL would be ambiguous."""

    name: str | None = None
    priority: int | None = None
    is_active: bool | None = None
    conditions: list[RuleCondition] | None = Field(default=None, min_length=1)
    actions: RuleActions | None = None


class RuleRead(BaseModel):
    id: UUID
    name: str | None
    priority: int
    is_active: bool
    conditions: list[RuleCondition]
    actions: RuleActions
    #: Existing transactions these conditions match (list endpoint only).
    match_count: int | None = None
    created_at: datetime
    updated_at: datetime


class RulePreviewRequest(BaseModel):
    conditions: list[RuleCondition] = Field(min_length=1)


class RulePreviewRead(BaseModel):
    match_count: int
    #: The most recent matches, newest first.
    sample: list[TransactionRead]


class RuleApplyRequest(BaseModel):
    """RULE-2's retroactive run. Deliberately explicit and filtered: rules never
    reach back over history on their own."""

    account_id: UUID | None = None
    date_from: date | None = None
    date_to: date | None = None
    #: Default: only fill gaps. Off, a rule also overwrites a category or payee
    #: the user set by hand, which is rarely what "apply my rules" means.
    only_uncategorised: bool = True
    #: Preview first — report what would change without writing anything.
    dry_run: bool = False


class RuleApplyChange(BaseModel):
    transaction_id: UUID
    rule_id: UUID
    set_category_id: UUID | None = None
    set_payee_id: UUID | None = None
    added_tag_ids: list[UUID] = Field(default_factory=list)


class RuleApplyResult(BaseModel):
    examined: int
    matched: int
    changed: int
    dry_run: bool
    changes: list[RuleApplyChange]


def to_read(rule: Any, match_count: int | None = None) -> RuleRead:
    """The JSONB comes back as plain dicts; re-validate so the API always emits
    the typed shape (and so a hand-edited row can't leak out malformed)."""
    return RuleRead(
        id=rule.id,
        name=rule.name,
        priority=rule.priority,
        is_active=rule.is_active,
        conditions=[RuleCondition.model_validate(c) for c in rule.conditions],
        actions=RuleActions.model_validate(rule.actions),
        match_count=match_count,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )
