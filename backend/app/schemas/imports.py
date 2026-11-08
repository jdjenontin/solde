from datetime import date as date_type
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class CsvMapping(BaseModel):
    """Column mapping for a CSV import — the client either provides it
    (after previewing the file's headers) or relies on these French-bank
    defaults. Saved per-bank profiles are an explicit v1 deferral (see
    `docs/import.md` §12)."""

    date_column: str = "Date"
    date_format: str = "%d/%m/%Y"
    description_columns: list[str] = Field(default_factory=lambda: ["Libellé"])
    amount_column: str | None = None
    debit_column: str | None = "Débit"
    credit_column: str | None = "Crédit"
    delimiter: str | None = None

    @model_validator(mode="after")
    def _check_amount_source(self) -> CsvMapping:
        if not self.amount_column and not (self.debit_column or self.credit_column):
            raise ValueError("Provide either amount_column or debit_column/credit_column.")
        return self


class ImportInspectRead(BaseModel):
    """What a file looks like *before* anything is parsed into transactions —
    lets the import screen show the detected columns, a few sample rows, and
    a pre-filled mapping the user can correct."""

    format: Literal["OFX", "CSV"]
    delimiter: str | None = None
    headers: list[str] = Field(default_factory=list)
    sample_rows: list[list[str]] = Field(default_factory=list)
    # `None` when the columns couldn't be recognised — the user maps by hand.
    suggested_mapping: CsvMapping | None = None


class SuggestedPayee(BaseModel):
    id: UUID | None
    name: str


class ImportRowRead(BaseModel):
    row_id: str
    date: date_type
    amount: int
    raw_description: str
    classification: Literal["NEW", "DUPLICATE", "NEEDS_REVIEW"]
    matched_transaction_id: UUID | None
    suggested_payee: SuggestedPayee | None
    suggested_category_id: UUID | None
    #: RULE-1/2. `excluded_by_rule` rows default to `skip` on commit; the user
    #: can still override that row by row.
    suggested_tag_ids: list[UUID] = Field(default_factory=list)
    excluded_by_rule: bool = False
    matched_rule_id: UUID | None = None
    #: Why it is DUPLICATE / NEEDS_REVIEW (EXTERNAL_ID, FINGERPRINT, FUZZY),
    #: or REPEATED_IN_FILE on a NEW row whose twin is earlier in this file.
    reason: Literal["EXTERNAL_ID", "FINGERPRINT", "FUZZY", "REPEATED_IN_FILE"] | None = None
    #: Where the suggested category came from: a rule, or the payee's default.
    category_source: Literal["RULE", "PAYEE"] | None = None


class ImportCounts(BaseModel):
    new: int
    duplicate: int
    review: int


class ImportPreviewRead(BaseModel):
    batch_id: UUID
    account_id: UUID
    format: Literal["OFX", "CSV"]
    #: The draft is discarded after this; resume it before then.
    expires_at: datetime
    counts: ImportCounts
    rows: list[ImportRowRead]


class ImportCommitRow(BaseModel):
    row_id: str
    action: Literal["import", "skip", "reconcile"]
    category_id: UUID | None = None
    payee_id: UUID | None = None
    payee_name: str | None = None
    # Only used for action="reconcile"; defaults to the row's own preview
    # `matched_transaction_id` when omitted.
    target_transaction_id: UUID | None = None


class ImportCommitRequest(BaseModel):
    rows: list[ImportCommitRow] = Field(default_factory=list)


class ImportCommitCounts(BaseModel):
    new: int
    skipped: int
    reconciled: int


class ImportCommitResult(BaseModel):
    batch_id: UUID
    committed: ImportCommitCounts


class ImportBatchSummary(BaseModel):
    batch_id: UUID
    account_id: UUID
    count: int
    date_from: date_type
    date_to: date_type
    imported_at: datetime
