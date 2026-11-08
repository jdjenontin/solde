from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Column, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow


class Rule(SQLModel, table=True):
    """RULE-1/2 — *if* the incoming row looks like this, *then* set that.

    `conditions` and `actions` are JSONB because the shape is a small DSL that
    will grow (new fields, new operators) and a column-per-operator table would
    have to be migrated every time. The app validates the shape on the way in
    (`app/schemas/rules.py`) so nothing unparseable is ever stored — the
    database's permissiveness is not an excuse for the service's.
    """

    __tablename__ = "rules"
    __table_args__ = (Index("ix_rules_user_id_priority", "user_id", "priority"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False)
    name: str | None = None
    #: Lower runs first; the first matching rule wins.
    priority: int = Field(default=0)
    is_active: bool = Field(default=True)
    conditions: list[dict[str, Any]] = Field(sa_column=Column(JSONB, nullable=False))
    actions: dict[str, Any] = Field(sa_column=Column(JSONB, nullable=False))
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
    updated_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())


class PayeeAlias(SQLModel, table=True):
    """RULE-3 — maps a messy bank string to a clean payee.

    `pattern` is stored already normalised (uppercase, accents stripped, digit
    runs dropped — `import_parsing.normalise`), because that is the form the
    incoming description is matched in. Storing it raw would mean normalising
    on every comparison and, worse, silently failing to match an alias the user
    typed with accents.
    """

    __tablename__ = "payee_aliases"
    __table_args__ = (Index("ix_payee_aliases_user_id_pattern", "user_id", "pattern"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", nullable=False)
    payee_id: UUID = Field(foreign_key="payees.id", nullable=False)
    pattern: str
    match_type: str = Field(default="CONTAINS")
    #: Where it came from: MANUAL (typed in), MERGE (a merged-away payee's
    #: name), IMPORT (the user corrected a payee in an import preview).
    source: str = Field(default="MANUAL")
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
