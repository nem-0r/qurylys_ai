"""Reject oversized request bodies before the multipart parser spools them to disk.

Starlette parses (and spools) the whole body before an endpoint or dependency runs, so the guard
must be ASGI middleware. Content-Length is checked up front; for chunked bodies without it the
received bytes are counted and the request is aborted at the limit. The streaming check in
`documents.service.upload_document` stays as the exact, final check.
"""

import contextlib
import re
from typing import Any

from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from qurylys.api.errors import problem_response
from qurylys.core.config import get_settings

UPLOAD_PATH = re.compile(r"^/api/v1/projects/[^/]+/documents/?$")
MULTIPART_OVERHEAD = 64 * 1024  # boundaries, part headers, doc_type field


class _BodyTooLarge(Exception):
    pass


class UploadSizeLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        limit = self._limit_for(scope)
        if limit is None:
            await self.app(scope, receive, send)
            return

        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            await self._reject(scope, receive, send, limit)
            return

        received = 0
        exceeded = False

        async def counting_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    exceeded = True
                    raise _BodyTooLarge
            return message

        async def guarded_send(message: Message) -> None:
            if not exceeded:  # the app's own reaction (usually a 400) is replaced by our 413
                await send(message)

        with contextlib.suppress(_BodyTooLarge):
            await self.app(scope, counting_receive, guarded_send)
        if exceeded:
            await self._reject(scope, receive, send, limit)

    @staticmethod
    def _limit_for(scope: Scope) -> int | None:
        """Upload route: file limit. Every other /api body (JSON): a small global cap (#9)."""
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH"):
            return None
        settings = get_settings()
        if scope["method"] == "POST" and UPLOAD_PATH.match(scope["path"]):
            return settings.max_upload_bytes + MULTIPART_OVERHEAD
        if scope["path"].startswith("/api/"):
            return settings.max_json_body_bytes
        return None

    @staticmethod
    async def _reject(scope: Scope, receive: Receive, send: Send, limit: int) -> None:
        request = Request(scope, receive)
        extra: dict[str, Any] = {"code": "E_TOO_LARGE"}
        response = problem_response(
            request,
            413,
            "payload-too-large",
            "Payload too large",
            f"Request body exceeds {limit} bytes",
            extra,
        )
        response.headers["Connection"] = "close"
        await response(scope, receive, send)
