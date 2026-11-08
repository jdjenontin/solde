from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT_ENV_FILE = Path(__file__).resolve().parent.parent.parent.parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_REPO_ROOT_ENV_FILE, extra="ignore")

    database_url: str = "postgresql+psycopg://solde:solde@localhost:5432/solde"
    # Apply Alembic migrations and seed the first admin at startup, under a
    # Postgres advisory lock so parallel instances don't race. On for the
    # Docker image and FastAPI Cloud (which has no release step); off in dev,
    # where `just migrate` / `just seed` do it.
    migrate_on_startup: bool = False

    # Dev-only: logs each request's query params, headers and body (redacted).
    debug: bool = False

    # The instance's local timezone. Anything the server decides "today" or
    # "the current month" from resolves here, so it agrees with the calendar
    # the browser shows (`lib/date.ts` `currentMonth()` is local-time). Under
    # plain UTC, an instance east of Greenwich spends the first hours of each
    # month disagreeing with its own users about which month it is.
    timezone: str = "Europe/Paris"

    secret_key: str
    session_cookie_name: str = "solde_session"
    session_cookie_secure: bool = False
    session_max_age_days: int = 30
    # SEC-1: readable by the SPA on purpose — it echoes the value back in the
    # `X-CSRF-Token` header (double submit). See `app/core/csrf.py`.
    csrf_cookie_name: str = "solde_csrf"

    # SEC-2: brute-force limits on /auth. Per-IP request rate, then a
    # per-account lockout after consecutive failed logins.
    auth_rate_limit: int = 20
    auth_rate_limit_window_seconds: int = 60
    login_max_attempts: int = 5
    login_lockout_seconds: int = 900

    # REC-2: the in-process sweep that posts due `auto_post` occurrences (on
    # startup, then on this interval). 0 turns it off — the test suite does.
    auto_post_interval_minutes: int = 60

    admin_email: str | None = None
    admin_password: str | None = None

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, value: str) -> str:
        """Hosted Postgres (Neon via FastAPI Cloud, Heroku-style providers)
        hands out `postgres://` / `postgresql://` URLs, which SQLAlchemy maps
        to psycopg2 — not installed. Pin the driver we ship."""
        for scheme in ("postgresql://", "postgres://"):
            if value.startswith(scheme):
                return "postgresql+psycopg://" + value.removeprefix(scheme)
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
