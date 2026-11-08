import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI

from app.api import api_router
from app.core.config import settings
from app.core.csrf import CSRFMiddleware
from app.core.errors import register_exception_handlers
from app.core.logging import RequestLoggingMiddleware, configure_logging
from app.jobs import auto_post_loop, migrate_and_seed

configure_logging()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    if settings.migrate_on_startup:
        await asyncio.to_thread(migrate_and_seed)
    task = asyncio.create_task(auto_post_loop()) if settings.auto_post_interval_minutes else None
    yield
    if task is not None:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Solde", lifespan=lifespan)

# The last one added is the outermost, so request logging wraps everything and
# a CSRF rejection still gets logged with its request id.
app.add_middleware(CSRFMiddleware)
app.add_middleware(RequestLoggingMiddleware)
register_exception_handlers(app)
app.include_router(api_router)

_frontend_build_dir = Path(__file__).resolve().parent.parent / "frontend_build"
if _frontend_build_dir.is_dir():
    app.frontend("/", directory=str(_frontend_build_dir))
