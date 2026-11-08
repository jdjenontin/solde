from sqlmodel import Session, select

from app.models.backup_run import BackupRun


class BackupRunRepository:
    """Instance-wide, like `UserRepository`: backups dump the whole database,
    so this table has no `user_id`. Rows are written by the backup scripts."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def latest(self) -> BackupRun | None:
        return self.session.exec(select(BackupRun).order_by(BackupRun.finished_at.desc())).first()
