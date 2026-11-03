"""FastAPI application entrypoint."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from qurylys import __version__
from qurylys.api.auth import ApiTokenMiddleware, warn_if_unauthenticated
from qurylys.api.errors import ApiProblem, install_error_handlers
from qurylys.api.upload_limit import UploadSizeLimitMiddleware
from qurylys.api.v1 import chat, documents, findings, jobs, projects, research, reviews
from qurylys.core.config import get_settings
from qurylys.db.session import engine


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    warn_if_unauthenticated(get_settings())
    yield


app = FastAPI(title="Qurylys AI", version=__version__, lifespan=_lifespan)
# Added before the request-id middleware so that one stays outermost and tags 413/401 responses.
app.add_middleware(UploadSizeLimitMiddleware)
app.add_middleware(ApiTokenMiddleware)  # outside the size limit: reject before reading a body
install_error_handlers(app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Location", "ETag", "X-Request-ID"],
)
for _router in (projects.router, documents.router, jobs.router, research.router, chat.router):
    app.include_router(_router, prefix="/api/v1")
app.include_router(findings.router, prefix="/api/v1")
app.include_router(reviews.router, prefix="/api/v1")


@app.exception_handler(OperationalError)
async def _db_unavailable(request, exc):  # type: ignore[no-untyped-def]
    from qurylys.api.errors import problem_response

    return problem_response(
        request, 503, "dependency-unavailable", "Database unavailable", None, {}
    )


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    """Liveness: the process is up. Does not touch dependencies."""
    return {"status": "ok", "version": __version__}


def _redis_ok() -> bool:
    try:
        client = redis.Redis.from_url(
            get_settings().redis_url, socket_connect_timeout=1, socket_timeout=1
        )
        try:
            return bool(client.ping())
        finally:
            client.close()
    except Exception:
        return False


@app.get("/health/ready", tags=["system"], response_model=None)
def readiness() -> JSONResponse:
    """Readiness: database and Redis reachable, else HTTP 503 (probes act on the status code)."""
    checks: dict[str, str] = {}
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except SQLAlchemyError:
        checks["database"] = "unavailable"
    checks["redis"] = "ok" if _redis_ok() else "unavailable"
    ready = all(v == "ok" for v in checks.values())
    return JSONResponse(
        {"status": "ok" if ready else "degraded", **checks}, status_code=200 if ready else 503
    )


__all__ = ["ApiProblem", "app"]
