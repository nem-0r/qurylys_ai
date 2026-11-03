"""RFC 9457 problem+json responses and request-id handling."""

import re
import uuid
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = structlog.get_logger()

PROBLEM_BASE = "https://qurylys.local/errors/"
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


class ApiProblem(Exception):
    def __init__(
        self,
        status: int,
        slug: str,
        title: str,
        detail: str | None = None,
        **extra: Any,
    ) -> None:
        super().__init__(title)
        self.status = status
        self.slug = slug
        self.title = title
        self.detail = detail
        self.extra = extra


def problem_response(
    request: Request, status: int, slug: str, title: str, detail: str | None, extra: dict[str, Any]
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": PROBLEM_BASE + slug,
        "title": title,
        "status": status,
        "instance": request.url.path,
        "request_id": getattr(request.state, "request_id", None),
        **extra,
    }
    if detail is not None:
        body["detail"] = detail
    return JSONResponse(body, status_code=status, media_type="application/problem+json")


def install_error_handlers(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        supplied = request.headers.get("x-request-id", "")
        request.state.request_id = supplied if _REQUEST_ID_RE.match(supplied) else str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(ApiProblem)
    async def _api_problem(request: Request, exc: ApiProblem) -> JSONResponse:
        return problem_response(request, exc.status, exc.slug, exc.title, exc.detail, exc.extra)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"loc": [str(p) for p in e["loc"]], "msg": e["msg"], "type": e["type"]}
            for e in exc.errors()
        ]
        return problem_response(
            request,
            422,
            "validation-error",
            "Validation error",
            "Request validation failed",
            {"errors": errors},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        titles = {404: "Not found", 405: "Method not allowed"}
        title = titles.get(exc.status_code, "HTTP error")
        response = problem_response(
            request, exc.status_code, f"http-{exc.status_code}", title, str(exc.detail), {}
        )
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        """Last resort: never echo exception text (SQL params, document text, keys) to clients.

        The log carries the request id, route and exception type only; messages of DB/HTTP
        client errors can embed parameters or response bodies and are deliberately dropped.
        """
        request_id = getattr(request.state, "request_id", None)
        if request_id is None:
            supplied = request.headers.get("x-request-id", "")
            request_id = supplied if _REQUEST_ID_RE.match(supplied) else str(uuid.uuid4())
            request.state.request_id = request_id
        log.error(
            "api.unhandled_exception",
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            exc_type=f"{type(exc).__module__}.{type(exc).__qualname__}",
            frames=_frames(exc),
        )
        response = problem_response(
            request,
            500,
            "internal-error",
            "Internal server error",
            "An unexpected error occurred; quote the request id when reporting it",
            {},
        )
        response.headers["X-Request-ID"] = request_id
        return response


def _frames(exc: BaseException, limit: int = 8) -> list[str]:
    """`file:line in func` of the innermost frames - no exception message, no locals."""
    out: list[str] = []
    tb = exc.__traceback__
    while tb is not None:
        code = tb.tb_frame.f_code
        out.append(f"{code.co_filename.rsplit('/', 1)[-1]}:{tb.tb_lineno} in {code.co_name}")
        tb = tb.tb_next
    return out[-limit:]
