"""DATA-1 — a full per-user data export, as JSON or as a zip of CSVs.

It mirrors the stored columns exactly (money stays integer centimes) rather
than the API's read shapes: an export is a portability artifact. Read-only,
and assembled in memory, which is fine at this instance's scale.
"""

import csv
import io
import zipfile
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from pydantic_core import to_jsonable_python
from sqlmodel import Session

from app.core.config import settings
from app.models.user import User
from app.repositories.export import ExportRepository

#: 2: table-driven — every user-owned table, every stored column.
FORMAT_VERSION = "2"

# Excel-on-Windows only recognises a UTF-8 CSV by its BOM; without it a French
# export renders "Alimentation" fine but "Santé" as mojibake.
_CSV_ENCODING = "utf-8-sig"

_README = """Export Solde
============

Un fichier CSV par table, plus README.txt.

- Encodage : UTF-8 avec BOM
- Séparateur : virgule (,) — RFC 4180
- Montants : entiers en centimes, signés (-1234 = -12,34 EUR)
- Dates : AAAA-MM-JJ ; horodatages : ISO 8601 (UTC)
- Les liens entre tables se font par identifiant (UUID)

Fichiers : {files}
"""


def export_json(session: Session, user: User, exported_at: datetime) -> dict[str, Any]:
    """One document; the `users` table is the single `user` record."""
    tables = ExportRepository(session).tables(user.id)
    _, (user_row,) = tables.pop("users")
    return to_jsonable_python(
        {
            "format_version": FORMAT_VERSION,
            "exported_at": exported_at,
            "user": user_row,
            **{name: rows for name, (_, rows) in tables.items()},
        }
    )


def export_csv_archive(session: Session, user: User) -> bytes:
    tables = ExportRepository(session).tables(user.id)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, (columns, rows) in tables.items():
            archive.writestr(f"{name}.csv", _write_csv(columns, rows))
        files = ", ".join(f"{name}.csv" for name in tables)
        archive.writestr("README.txt", _README.format(files=files).encode("utf-8"))
    return buffer.getvalue()


def _write_csv(columns: list[str], rows: list[dict[str, Any]]) -> bytes:
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=columns, lineterminator="\r\n")
    writer.writeheader()
    for row in rows:
        # UUIDs/dates/enums in their wire form; None is an empty cell rather
        # than the string "None".
        writer.writerow({k: "" if v is None else to_jsonable_python(v) for k, v in row.items()})
    return out.getvalue().encode(_CSV_ENCODING)


def filename(exported_at: datetime, extension: str) -> str:
    """Dated in the instance's local timezone, so the name matches the day the
    user pressed the button (see `budgets.month_of`)."""
    local_date = exported_at.astimezone(ZoneInfo(settings.timezone)).date()
    return f"solde-export-{local_date.isoformat()}.{extension}"


def now() -> datetime:
    return datetime.now(UTC)
