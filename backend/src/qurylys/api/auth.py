"""Optional single-tenant bearer-token authentication for every /api/* request.

`QURYLYS_API_TOKEN` unset  -> open API (trusted local dev; loud warning when env != dev).
`QURYLYS_API_TOKEN` set    -> `Authorization: Bearer <token>` required, constant-time compare.
Health endpoints live outside /api and stay open. Per-project authorization (who may see which
project) is out of scope: one token = full access (docs/SECURITY_HARDENING.md).
"""

import hmac
import logging

from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from qurylys.api.errors import problem_response
from qurylys.core.config import Settings, get_settings

_log = logging.getLogger("qurylys.security")


def warn_if_unauthenticated(settings: Settings) -> bool:
    """Log a loud warning when the API is open outside dev. Returns True if it warned."""
    if settings.api_token is None and settings.env != "dev":
        _log.warning(
            "SECURITY: QURYLYS_API_TOKEN is not set while env=%s - the API is UNAUTHENTICATED. "
            "Set QURYLYS_API_TOKEN before exposing this service beyond localhost.",
            settings.env,
        )
        return True
    return False


def _bearer(headers: list[tuple[bytes, bytes]]) -> bytes | None:
    for name, value in headers:
        if name == b"authorization":
            scheme, _, token = value.partition(b" ")
            if scheme.lower() == b"bearer" and token:
                return token.strip()
            return None
    return None


class ApiTokenMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return
        secret = get_settings().api_token
        if secret is None:
            await self.app(scope, receive, send)
            return
        supplied = _bearer(scope["headers"])
        expected = secret.get_secret_value().encode()
        if supplied is not None and hmac.compare_digest(supplied, expected):
            await self.app(scope, receive, send)
            return
        response = problem_response(
            Request(scope, receive),
            401,
            "unauthorized",
            "Authentication required",
            "Missing or invalid bearer token",
            {},
        )
        response.headers["WWW-Authenticate"] = "Bearer"
        await response(scope, receive, send)
