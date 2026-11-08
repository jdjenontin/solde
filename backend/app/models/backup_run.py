from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Column
from sqlmodel import Field, SQLModel

from app.models._util import timestamp_column, utcnow


class BackupRun(SQLModel, table=True):
    """DATA-4 — the record `scripts/backup.sh` and the compose sidecar write
    after each `pg_dump`, so the settings page can say when the last backup
    happened. Instance-wide (no `user_id`): backups dump the whole database.
    Written by `psql`, never by the app."""

    __tablename__ = "backup_runs"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    finished_at: datetime = Field(default_factory=utcnow, sa_column=timestamp_column())
    filename: str
    size_bytes: int = Field(sa_column=Column(BigInteger, nullable=False))
