from datetime import datetime

from pydantic import BaseModel


class BackupStatusRead(BaseModel):
    """DATA-4 as the settings page sees it. All `None` when no backup has
    been recorded — on FastAPI Cloud, where the database provider (Neon)
    keeps its own point-in-time history and `just backup` doesn't run."""

    last_backup_at: datetime | None
    filename: str | None
    size_bytes: int | None
