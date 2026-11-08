import json
from uuid import UUID

from fastapi import APIRouter, File, Form, UploadFile

from app.core.deps import CurrentUser, DbSession
from app.core.errors import UnprocessableError
from app.schemas.imports import (
    CsvMapping,
    ImportBatchSummary,
    ImportCommitRequest,
    ImportCommitResult,
    ImportCounts,
    ImportInspectRead,
    ImportPreviewRead,
    ImportRowRead,
    SuggestedPayee,
)
from app.services import imports as imports_service
from app.services.imports import DraftBatch

router = APIRouter(prefix="/imports", tags=["imports"])


def _to_preview_read(batch: DraftBatch) -> ImportPreviewRead:
    counts = ImportCounts(
        new=sum(1 for r in batch.rows if r.classification == "NEW"),
        duplicate=sum(1 for r in batch.rows if r.classification == "DUPLICATE"),
        review=sum(1 for r in batch.rows if r.classification == "NEEDS_REVIEW"),
    )
    rows = [
        ImportRowRead(
            row_id=r.row_id,
            date=r.date,
            amount=r.amount,
            raw_description=r.raw_description,
            classification=r.classification,
            matched_transaction_id=r.matched_transaction_id,
            suggested_payee=(
                SuggestedPayee(id=r.suggested_payee_id, name=r.suggested_payee_name)
                if r.suggested_payee_name
                else None
            ),
            suggested_category_id=r.suggested_category_id,
            suggested_tag_ids=r.suggested_tag_ids,
            excluded_by_rule=r.excluded_by_rule,
            matched_rule_id=r.matched_rule_id,
            reason=r.reason,
            category_source=r.category_source,
        )
        for r in batch.rows
    ]
    return ImportPreviewRead(
        batch_id=batch.id,
        account_id=batch.account_id,
        format=batch.format,
        expires_at=batch.created_at + imports_service.DRAFT_TTL,
        counts=counts,
        rows=rows,
    )


@router.post("", response_model=ImportPreviewRead, status_code=201)
async def create_import(
    user: CurrentUser,
    session: DbSession,
    account_id: UUID = Form(...),
    mapping: str | None = Form(default=None),
    file: UploadFile = File(...),
) -> ImportPreviewRead:
    csv_mapping: CsvMapping | None = None
    if mapping:
        try:
            csv_mapping = CsvMapping.model_validate(json.loads(mapping))
        except (json.JSONDecodeError, ValueError) as exc:
            raise UnprocessableError(f"Invalid column mapping: {exc}") from exc

    raw = await file.read()
    batch = imports_service.create_preview(
        session, user, account_id=account_id, raw=raw, mapping=csv_mapping
    )
    return _to_preview_read(batch)


@router.post("/inspect", response_model=ImportInspectRead)
async def inspect_file(user: CurrentUser, file: UploadFile = File(...)) -> ImportInspectRead:
    """Peek at an uploaded file without parsing or storing anything: returns
    the detected format and, for CSV, the header row, a few sample rows and
    an auto-detected column mapping the user can review before importing."""
    raw = await file.read()
    return imports_service.inspect_file(raw)


@router.get("", response_model=list[ImportBatchSummary])
def list_imports(
    user: CurrentUser,
    session: DbSession,
) -> list[ImportBatchSummary]:
    return imports_service.list_batches(session, user)


@router.get("/{batch_id}", response_model=ImportPreviewRead)
def get_import(batch_id: UUID, user: CurrentUser, session: DbSession) -> ImportPreviewRead:
    batch = imports_service.get_preview(session, user, batch_id)
    return _to_preview_read(batch)


@router.post("/{batch_id}/commit", response_model=ImportCommitResult)
def commit_import(
    batch_id: UUID,
    body: ImportCommitRequest,
    user: CurrentUser,
    session: DbSession,
) -> ImportCommitResult:
    return imports_service.commit_import(session, user, batch_id, body.rows)


@router.delete("/{batch_id}", status_code=204)
def undo_import(
    batch_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> None:
    imports_service.undo_import(session, user, batch_id)
