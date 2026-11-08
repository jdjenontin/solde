"""SEC-1 — double-submit CSRF protection for the cookie-authenticated web client.

The session cookie is `SameSite=Lax`, which already blocks cross-site *form*
POSTs in current browsers; this closes the rest of the gap without a server-side
token store:

- every response that arrives without one gets a random, **non-HttpOnly**
  `solde_csrf` cookie (the SPA must be able to read it);
- every unsafe request must echo it back in `X-CSRF-Token`. An attacker's page
  can make the browser *send* the cookie but cannot *read* it, so it cannot
  produce the header.
"""

import secrets
from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.status import HTTP_403_FORBIDDEN

from app.core.config import settings
from app.core.errors import error_response
from app.core.security import SESSION_MAX_AGE_SECONDS

CSRF_HEADER_NAME = "X-CSRF-Token"
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_TOKEN_BYTES = 32


def _new_token() -> str:
    return secrets.token_urlsafe(_TOKEN_BYTES)


class CSRFMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        cookie_token = request.cookies.get(settings.csrf_cookie_name)

        if request.method in _UNSAFE_METHODS:
            header_token = request.headers.get(CSRF_HEADER_NAME)
            if not cookie_token or not header_token:
                return self._reject(request, "Missing CSRF token.")
            if not secrets.compare_digest(cookie_token, header_token):
                return self._reject(request, "Invalid CSRF token.")

        response = await call_next(request)
        if cookie_token is None:
            self._issue(response, _new_token())
        return response

    def _issue(self, response: Response, token: str) -> None:
        response.set_cookie(
            key=settings.csrf_cookie_name,
            value=token,
            max_age=SESSION_MAX_AGE_SECONDS,
            httponly=False,  # deliberate: the SPA reads this one to echo it back
            secure=settings.session_cookie_secure,
            samesite="lax",
            path="/",
        )

    def _reject(self, request: Request, message: str) -> Response:
        # Seed a token on the way out when the client had none, so a legitimate
        # first-request-is-a-POST client can simply retry instead of deadlocking.
        response = error_response(HTTP_403_FORBIDDEN, "CSRF_FAILED", message)
        if request.cookies.get(settings.csrf_cookie_name) is None:
            self._issue(response, _new_token())
        return response
