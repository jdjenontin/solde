from enum import StrEnum
from typing import Any

from fastapi import APIRouter, Query, Response

from app.core.deps import CurrentUser, DbSession
from app.services import export as export_service

router = APIRouter(prefix="/export", tags=["export"])


class ExportFormat(StrEnum):
    JSON = "json"
    CSV = "csv"


@router.get(
    "",
    responses={
        200: {
            "description": "The full export: a JSON document, or a zip of one CSV per table.",
            "content": {"application/json": {}, "application/zip": {}},
        }
    },
)
def export_data(
    response: Response,
    user: CurrentUser,
    session: DbSession,
    format_: ExportFormat = Query(default=ExportFormat.JSON, alias="format"),
) -> Any:
    """DATA-1 — everything the authenticated user owns, in one download."""
    exported_at = export_service.now()
    name = export_service.filename(exported_at, "zip" if format_ is ExportFormat.CSV else "json")
    headers = {"content-disposition": f'attachment; filename="{name}"'}
    if format_ is ExportFormat.CSV:
        return Response(
            content=export_service.export_csv_archive(session, user),
            media_type="application/zip",
            headers=headers,
        )
    response.headers.update(headers)
    return export_service.export_json(session, user, exported_at)
