from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, File, Response, UploadFile

from app.core.deps import CurrentUser, DbSession
from app.schemas.attachments import AttachmentRead
from app.services import attachments as attachments_service

router = APIRouter(prefix="/transactions/{transaction_id}/attachments", tags=["attachments"])


@router.get("", response_model=list[AttachmentRead])
def list_attachments(
    transaction_id: UUID, user: CurrentUser, session: DbSession
) -> list[AttachmentRead]:
    rows = attachments_service.list_attachments(session, user, transaction_id)
    return [AttachmentRead.model_validate(a, from_attributes=True) for a in rows]


@router.post("", response_model=AttachmentRead, status_code=201)
async def add_attachment(
    transaction_id: UUID, user: CurrentUser, session: DbSession, file: UploadFile = File(...)
) -> AttachmentRead:
    """TXN-9 — JPEG, PNG, WebP or PDF (sniffed from the bytes), ≤ 10 MiB."""
    # One byte over the cap is enough to refuse; never read a huge upload whole.
    content = await file.read(attachments_service.MAX_BYTES + 1)
    attachment = attachments_service.add_attachment(
        session, user, transaction_id, filename=file.filename or "", content=content
    )
    return AttachmentRead.model_validate(attachment, from_attributes=True)


@router.get(
    "/{attachment_id}",
    response_class=Response,
    responses={200: {"description": "The file itself, inline with its original name."}},
)
def get_attachment(
    transaction_id: UUID, attachment_id: UUID, user: CurrentUser, session: DbSession
) -> Response:
    attachment, content = attachments_service.get_attachment(
        session, user, transaction_id, attachment_id
    )
    return Response(
        content=content,
        media_type=attachment.content_type,
        headers={
            "content-disposition": f"inline; filename*=UTF-8''{quote(attachment.filename)}",
            "cache-control": "private, max-age=31536000, immutable",
        },
    )


@router.delete("/{attachment_id}", status_code=204)
def delete_attachment(
    transaction_id: UUID, attachment_id: UUID, user: CurrentUser, session: DbSession
) -> None:
    attachments_service.delete_attachment(session, user, transaction_id, attachment_id)
