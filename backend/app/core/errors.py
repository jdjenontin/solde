import logging
import traceback
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings

logger = logging.getLogger("solde.error")


class DomainError(Exception):
    """Base for errors services raise; mapped to the API error envelope."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    code: str = "ERROR"

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}
        # Response headers the status code implies — `Retry-After` on a 429.
        self.headers = headers or {}


class NotFoundError(DomainError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "NOT_FOUND"


class UnauthorizedError(DomainError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "UNAUTHORIZED"


class ForbiddenError(DomainError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "FORBIDDEN"


class ConflictError(DomainError):
    status_code = status.HTTP_409_CONFLICT
    code = "CONFLICT"


class UnprocessableError(DomainError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "UNPROCESSABLE"


class TooManyRequestsError(DomainError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "TOO_MANY_REQUESTS"


_APP_DIR = str(Path(__file__).resolve().parent.parent)


def _origin(exc: BaseException) -> str:
    """`services/transactions.py:88 in create_transaction` — the innermost frame
    inside the app that raised, skipping the FastAPI/anyio frames around it."""
    frames = [f for f in traceback.extract_tb(exc.__traceback__) if f.filename.startswith(_APP_DIR)]
    if not frames:
        return ""
    frame = frames[-1]
    relative = Path(frame.filename).relative_to(_APP_DIR)
    return f" raised at {relative}:{frame.lineno} in {frame.name}"


def _envelope(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details or {}}}


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    """The error envelope as a ready response — for the places that can't raise
    a `DomainError`, i.e. middleware, which sits outside the exception handlers."""
    return JSONResponse(status_code=status_code, content=_envelope(code, message, details))


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
        # Server faults get a full stack trace; the expected 4xx get one line,
        # plus (in dev) the service method that rejected the request.
        server_fault = exc.status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR
        logger.log(
            logging.ERROR if server_fault else logging.WARNING,
            "%s %s -> %s %s: %s%s%s",
            request.method,
            request.url.path,
            exc.status_code,
            exc.code,
            exc.message,
            f" details={exc.details}" if exc.details else "",
            _origin(exc) if settings.debug else "",
            exc_info=server_fault,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(exc.code, exc.message, exc.details),
            headers=exc.headers or None,
        )

    @app.exception_handler(IntegrityError)
    async def _integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
        # A unique/FK constraint refused the write. Services check the common
        # cases up front and raise `ConflictError` with a useful message; this
        # is the backstop for the genuine race two requests can still lose, and
        # turns it into a 409 rather than a 500 — the constraint did its job.
        logger.warning(
            "%s %s -> 409 CONFLICT (database constraint): %s",
            request.method,
            request.url.path,
            exc.orig,
        )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=_envelope("CONFLICT", "That record already exists."),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_exception_handler(request: Request, exc: StarletteHTTPException) -> Response:
        # Routing-level failures (404, 405) never reach a service, so nothing
        # else would explain them. Response shape stays FastAPI's default.
        logger.warning(
            "%s %s -> %s: %s", request.method, request.url.path, exc.status_code, exc.detail
        )
        return await http_exception_handler(request, exc)

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # A custom `@model_validator` raising a plain `ValueError` leaves a
        # `ctx: {"error": <exception>}` entry in FastAPI's already-extracted
        # error dicts that `json.dumps` can't serialize — drop `ctx` before
        # it crashes the response.
        errors = [{k: v for k, v in error.items() if k != "ctx"} for error in exc.errors()]
        for error in errors:
            logger.warning(
                "%s %s -> 400 VALIDATION_ERROR at %s: %s (%s)",
                request.method,
                request.url.path,
                ".".join(str(part) for part in error.get("loc", ())) or "<body>",
                error.get("msg", ""),
                error.get("type", ""),
            )
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=_envelope("VALIDATION_ERROR", "Invalid request.", {"errors": errors}),
        )
