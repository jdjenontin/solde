"""What the process does on its own, outside any request.

- `migrate_and_seed` — Alembic `upgrade head` plus the first-admin seed, at
  startup when `MIGRATE_ON_STARTUP` is on. Hosts like FastAPI Cloud have no
  release step, and every instance runs it, so it holds a Postgres advisory
  lock: the first instance migrates, the rest wait and find nothing to do.
- REC-2's `auto_post` sweep — posts every due occurrence of every active
  user's `auto_post` schedules, on startup and then every
  `AUTO_POST_INTERVAL_MINUTES` (a scaled-to-zero instance sweeps when it wakes).
  Idempotent by construction — the partial unique index on `(scheduled_id,
  date)` means a second run, a second instance or a catch-up after days of
  downtime posts each occurrence exactly once; the try-lock just spares the
  instances that lose the race a pointless 409.
"""

import asyncio
import logging
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlmodel import Session, select

from app.core.config import settings
from app.core.db import advisory_lock, engine
from app.models.transaction import Transaction
from app.models.user import User
from app.repositories.users import UserRepository
from app.services import notifications as notifications_service
from app.services import schedules as schedules_service

logger = logging.getLogger("solde.jobs")

_BACKEND_DIR = Path(__file__).resolve().parent.parent
# Arbitrary, fixed per purpose: Postgres advisory locks are keyed by bigint.
_MIGRATE_LOCK = 0x50_1DE_001
_AUTO_POST_LOCK = 0x50_1DE_002


def migrate_and_seed() -> None:
    with advisory_lock(_MIGRATE_LOCK, wait=True):
        config = AlembicConfig(str(_BACKEND_DIR / "alembic.ini"))
        config.set_main_option("script_location", str(_BACKEND_DIR / "migrations"))
        config.attributes["configure_logger"] = False
        command.upgrade(config, "head")

        # Imported here: `app.seed` is also a script entry point.
        from app.seed import seed_admin_user

        with Session(engine) as session:
            if settings.admin_email and settings.admin_password:
                admin = seed_admin_user(session)
                if admin is not None:
                    logger.info("seeded the first admin: %s", admin.email)
            elif UserRepository(session).count() == 0:
                logger.warning("no users yet: set ADMIN_EMAIL / ADMIN_PASSWORD to seed an admin")


def auto_post_all_users(session: Session) -> list[Transaction]:
    posted: list[Transaction] = []
    for user in session.exec(select(User).where(User.is_active.is_(True))).all():
        for transaction in schedules_service.run_auto_post(session, user):
            logger.info(
                "posted %s %s on %s for %s",
                transaction.type.value,
                transaction.amount,
                transaction.date,
                user.email,
            )
            posted.append(transaction)
        # NOTIF-1: after posting, so a just-posted bill isn't flagged as due.
        notifications_service.refresh(session, user)
    return posted


def _sweep() -> None:
    with advisory_lock(_AUTO_POST_LOCK, wait=False) as acquired:
        if not acquired:
            return  # another instance is sweeping right now
        # A job owns its session; services never open one (the unit-of-work rule).
        with Session(engine) as session:
            auto_post_all_users(session)


async def auto_post_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(_sweep)
        except Exception:
            # Log and keep the loop alive: the next tick catches up.
            logger.exception("auto-post sweep failed")
        await asyncio.sleep(settings.auto_post_interval_minutes * 60)
