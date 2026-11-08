"""Application logging: a configured root handler plus request logging.

With `DEBUG=true` (dev) each request logs its query params, headers and body,
then a timing line — enough to replay a failing call by hand. Sensitive values
are redacted and large or binary bodies (file uploads) are never read into
memory. Uvicorn's own coloured access log is left alone; ours reuses uvicorn's
formatter so the two read as one stream.
"""

import json
import logging
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any
from urllib.parse import parse_qs

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import settings

logger = logging.getLogger("solde.request")

request_id_var: ContextVar[str] = ContextVar("request_id", default="")

# Uvicorn's formatter gives us its coloured, tty-aware `levelprefix`; falling
# back keeps the app importable if uvicorn isn't installed (e.g. under Gunicorn).
try:
    from uvicorn.logging import DefaultFormatter as _BaseFormatter

    _FORMAT = "%(levelprefix)s %(request_id)s%(name)s: %(message)s"
except ImportError:  # pragma: no cover
    _BaseFormatter = logging.Formatter  # type: ignore[assignment,misc]
    _FORMAT = "%(levelname)-8s %(request_id)s%(name)s: %(message)s"

# Substring match: catches password / current_password / jwt_secret / api_token…
_SENSITIVE_KEY_PARTS = ("password", "secret", "token", "authorization")
_SENSITIVE_HEADERS = frozenset({"authorization", "cookie", "set-cookie", "proxy-authorization"})
_REDACTED = "***"

# Only these get read; anything else (multipart uploads, octet-stream) is
# reported by size alone so an OFX/CSV import never lands in the log.
_READABLE_CONTENT_TYPES = ("application/json", "application/x-www-form-urlencoded", "text/")
_MAX_BODY_BYTES = 8192


class _SoldeFormatter(_BaseFormatter):  # type: ignore[valid-type,misc]
    """Uvicorn's formatter plus a dimmed `[request-id] ` prefix (empty outside
    of a request, so startup lines stay clean)."""

    def formatMessage(self, record: logging.LogRecord) -> str:
        request_id = request_id_var.get()
        prefix = f"[{request_id}] " if request_id else ""
        if prefix and getattr(self, "use_colors", False):
            prefix = f"\x1b[2m{prefix}\x1b[0m"
        record.request_id = prefix
        return super().formatMessage(record)


def configure_logging() -> None:
    """Install the root handler. Idempotent, and safe to call after uvicorn has
    configured its own loggers — those don't propagate, so they keep their
    colours and we only handle records from everything else."""
    root = logging.getLogger()
    if not any(getattr(h, "_solde", False) for h in root.handlers):
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(_SoldeFormatter(_FORMAT))
        handler._solde = True  # type: ignore[attr-defined]
        root.addHandler(handler)

    # Root stays at INFO so `debug` doesn't drag in asyncio/sqlalchemy chatter —
    # only our own loggers go verbose.
    root.setLevel(logging.INFO)
    logging.getLogger("solde").setLevel(logging.DEBUG if settings.debug else logging.INFO)


def _is_sensitive(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in _SENSITIVE_KEY_PARTS)


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _REDACTED if _is_sensitive(str(k)) else _redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


def _format_body(raw: bytes, content_type: str) -> str:
    if content_type.startswith("application/json"):
        try:
            return json.dumps(_redact(json.loads(raw)), ensure_ascii=False)
        except (ValueError, UnicodeDecodeError):
            pass  # malformed JSON is exactly what we want to see — fall through
    if content_type.startswith("application/x-www-form-urlencoded"):
        try:
            parsed = parse_qs(raw.decode("utf-8"))
            return json.dumps(_redact(parsed), ensure_ascii=False)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace")


async def _describe_body(request: Request) -> str:
    content_type = request.headers.get("content-type", "")
    length = request.headers.get("content-length")
    if not content_type or length in (None, "0"):
        return "<empty>"
    if not content_type.startswith(_READABLE_CONTENT_TYPES):
        return f"<{content_type}, {length} bytes, not logged>"
    if length is not None and length.isdigit() and int(length) > _MAX_BODY_BYTES:
        return f"<{content_type}, {length} bytes, too large to log>"

    # Starlette's BaseHTTPMiddleware caches the body and replays it downstream,
    # so consuming it here does not starve the endpoint.
    raw = await request.body()
    if len(raw) > _MAX_BODY_BYTES:
        return _format_body(raw[:_MAX_BODY_BYTES], content_type) + " …<truncated>"
    return _format_body(raw, content_type)


def _describe_headers(request: Request) -> str:
    items = {
        key: (_REDACTED if key.lower() in _SENSITIVE_HEADERS else value)
        for key, value in request.headers.items()
    }
    return json.dumps(items, ensure_ascii=False)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        token = request_id_var.set(uuid.uuid4().hex[:8])
        started = time.perf_counter()
        try:
            if logger.isEnabledFor(logging.DEBUG):
                logger.debug("--> %s %s", request.method, request.url.path)
                if request.url.query:
                    logger.debug("    query   %s", _redact(parse_qs(request.url.query)))
                logger.debug("    headers %s", _describe_headers(request))
                logger.debug("    body    %s", await _describe_body(request))

            response = await call_next(request)
            elapsed_ms = (time.perf_counter() - started) * 1000
            # Debug-only: at INFO uvicorn's own coloured access log already
            # carries method/path/status, and two lines per request is noise.
            logger.debug(
                "<-- %s %s %s in %.1fms",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
            )
            return response
        except Exception:
            elapsed_ms = (time.perf_counter() - started) * 1000
            logger.exception(
                "%s %s -> unhandled error after %.1fms",
                request.method,
                request.url.path,
                elapsed_ms,
            )
            raise
        finally:
            request_id_var.reset(token)
