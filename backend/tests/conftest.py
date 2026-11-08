"""Integration test fixtures — real Postgres via testcontainers, migrated
with the actual Alembic migrations (not create_all), so a schema drift bug
shows up in tests the same way it would in dev/prod."""

import atexit
import os
from collections.abc import Iterator
from pathlib import Path

from testcontainers.community.postgres import PostgresContainer

BACKEND_DIR = Path(__file__).resolve().parent.parent

# The DB URL must be set before anything imports `app.core.config` (its
# Settings singleton is built at import time), so the container is started
# and the env var is set at module import time, before any `app.*` import.
_postgres = PostgresContainer("postgres:18-alpine", driver="psycopg")
_postgres.start()
# `.stop()` does a `force=True` remove, not just a stop — relying on the
# Ryuk reaper alone can leave stopped-but-not-removed containers behind.
atexit.register(_postgres.stop)
os.environ["DATABASE_URL"] = _postgres.get_connection_url()
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-bytes-long")
# The in-process auto-post sweep would write outside the per-test rollback.
os.environ["AUTO_POST_INTERVAL_MINUTES"] = "0"

from typing import Any

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlmodel import Session

from app.api import auth as auth_api
from app.core.config import settings
from app.core.csrf import CSRF_HEADER_NAME
from app.core.db import engine, get_session
from app.main import app


def _run_migrations() -> None:
    config = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.attributes["configure_logger"] = False  # or alembic.ini disables the app's loggers
    command.upgrade(config, "head")


@pytest.fixture(scope="session", autouse=True)
def _migrated_db() -> None:
    _run_migrations()


@pytest.fixture()
def session() -> Iterator[Session]:
    """One connection + outer transaction per test; the app's own
    `session.commit()` calls only commit a nested savepoint, so the whole
    test is rolled back at teardown regardless of what the code under test
    commits."""
    connection = engine.connect()
    transaction = connection.begin()
    db_session = Session(bind=connection, join_transaction_mode="create_savepoint")

    yield db_session

    db_session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture(autouse=True)
def _reset_auth_throttles() -> None:
    """SEC-2's counters are process-wide by design, so without this the whole
    suite's logins would share one budget and later tests would 429."""
    auth_api._ip_limiter.clear()
    auth_api._login_lockout.clear()


class _BrowserClient(TestClient):
    """A client that plays by SEC-1's rules: it echoes the `solde_csrf` cookie
    back in the `X-CSRF-Token` header, exactly as the SPA does. Tests that mean
    to exercise CSRF itself use a raw `TestClient` instead."""

    def request(self, method: str, url: str, **kwargs: Any) -> Response:  # type: ignore[override]
        token = self.cookies.get(settings.csrf_cookie_name)
        if token is not None:
            headers = dict(kwargs.pop("headers", None) or {})
            headers.setdefault(CSRF_HEADER_NAME, token)
            kwargs["headers"] = headers
        return super().request(method, url, **kwargs)


@pytest.fixture()
def client(session: Session) -> Iterator[TestClient]:
    def _override_get_session() -> Iterator[Session]:
        # Like `get_session`'s `with Session(...)`: a failed request leaves
        # nothing behind (here: back to the test's savepoint).
        try:
            yield session
        except Exception:
            session.rollback()
            raise

    app.dependency_overrides[get_session] = _override_get_session
    with _BrowserClient(app) as test_client:
        # One safe request to pick up the CSRF cookie, like the browser loading
        # the SPA before it posts anything.
        test_client.get("/api/v1/auth/me")
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def raw_client(session: Session) -> Iterator[TestClient]:
    """Same wiring as `client`, but with no CSRF header handling — for the
    tests that check what happens when a request omits or fakes the token."""

    def _override_get_session() -> Iterator[Session]:
        # Like `get_session`'s `with Session(...)`: a failed request leaves
        # nothing behind (here: back to the test's savepoint).
        try:
            yield session
        except Exception:
            session.rollback()
            raise

    app.dependency_overrides[get_session] = _override_get_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
