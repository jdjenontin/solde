from fastapi import APIRouter

from app.core.deps import AdminUser, DbSession
from app.repositories.backups import BackupRunRepository
from app.schemas.system import BackupStatusRead

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/backup", response_model=BackupStatusRead)
def backup_status(_admin: AdminUser, session: DbSession) -> BackupStatusRead:
    """The latest backup `just backup` or the compose sidecar recorded."""
    latest = BackupRunRepository(session).latest()
    return BackupStatusRead(
        last_backup_at=latest.finished_at if latest else None,
        filename=latest.filename if latest else None,
        size_bytes=latest.size_bytes if latest else None,
    )
