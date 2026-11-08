from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import func, select
from sqlmodel import Session, create_engine

from app.core.config import settings

# Pre-ping: a hosted Postgres (Neon) suspends idle compute and drops its
# connections, and a scaled-to-zero app wakes up holding dead ones.
engine = create_engine(settings.database_url, pool_pre_ping=True)


def get_session() -> Iterator[Session]:
    """One Session per request (the unit of work). Rolls back on any
    exception; the outermost service is the only thing that commits."""
    with Session(engine) as session:
        yield session


@contextmanager
def advisory_lock(key: int, *, wait: bool) -> Iterator[bool]:
    """A Postgres session-level advisory lock, held on a dedicated connection
    so it can't leak back into the pool. Yields whether it was acquired —
    always True when `wait`; with `wait=False` another holder means skip."""
    with engine.connect() as connection:
        if wait:
            connection.execute(select(func.pg_advisory_lock(key)))
            acquired = True
        else:
            acquired = bool(connection.execute(select(func.pg_try_advisory_lock(key))).scalar())
        try:
            yield acquired
        finally:
            if acquired:
                connection.execute(select(func.pg_advisory_unlock(key)))
