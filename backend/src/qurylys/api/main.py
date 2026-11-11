"""FastAPI application entrypoint."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from qurylys import __version__
from qurylys.api.auth import ApiTokenMiddleware, warn_if_unauthenticated
from qurylys.api.capabilities import database_state, qdrant_state, storage_state
from qurylys.api.errors import ApiProblem, install_error_handlers
from qurylys.api.metrics import ObservabilityMiddleware
from qurylys.api.metrics import router as metrics_router
from qurylys.api.upload_limit import UploadSizeLimitMiddleware
from qurylys.api.v1 import (
    audit,
    chat,
    documents,
    findings,
    jobs,
    packages,
    projects,
    research,
    reviews,
)
from qurylys.api.v1 import (
    eval as eval_api,
)
from qurylys.core import heartbeat
from qurylys.core.config import get_settings
from qurylys.core.logging import configure_logging

configure_logging()  # JSON (prod) / console (dev) for structlog AND uvicorn/celery stdlib records


def _warm_enabled() -> bool:
    """Warm E5 only when chat is configured (otherwise the model is never needed here)."""
    from qurylys.agents.model import ChatSettings
    from qurylys.retrieval.indexing import get_index_settings

    return get_index_settings().warm_embedder and ChatSettings().model_config_or_none() is not None


def _prepare_retrieval() -> None:
    """Background: make sure the project_docs collection exists, then load E5 (if enabled).
    Never raises: readiness reports the embedder state instead."""
    import structlog

    from qurylys.api.v1.chat import _embedder
    from qurylys.retrieval.indexing import ensure_project_docs_collection, get_index

    log = structlog.get_logger()
    try:
        ensure_project_docs_collection(get_index())
    except Exception as exc:  # Qdrant down at boot: the index task ensures it again
        log.warning("retrieval.ensure_collection_failed", error=type(exc).__name__)
    if _warm_enabled():
        try:
            _embedder().load()
        except Exception as exc:
            log.error("retrieval.embedder_warmup_failed", error=type(exc).__name__)


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    warn_if_unauthenticated(get_settings())
    task = asyncio.create_task(asyncio.to_thread(_prepare_retrieval))  # does not delay startup
    try:
        yield
    finally:
        task.cancel()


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
for _router in (
    projects.router,
    documents.router,
    jobs.router,
    research.router,
    chat.router,
    audit.router,
    packages.router,
    eval_api.router,
):
    app.include_router(_router, prefix="/api/v1")
app.include_router(findings.router, prefix="/api/v1")
app.include_router(reviews.router, prefix="/api/v1")
app.include_router(metrics_router)
# Added last = outermost: request id + log context + access log + HTTP metrics for every response.
app.add_middleware(ObservabilityMiddleware)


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


@app.get("/health/retrieval", tags=["system"])
def retrieval_health() -> dict[str, object]:
    """Embedder state (unloaded | loading | ready | failed) and the pinned model revision."""
    from qurylys.api.v1.chat import _embedder
    from qurylys.retrieval.indexing import current_index_version

    emb = _embedder()
    return {
        "embedder": emb.state,
        "model": emb.model_id,
        "revision": emb.revision,
        "index_version": current_index_version(),
        "warmup_enabled": _warm_enabled(),
    }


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


def _worker_liveness() -> dict[str, str]:
    """Worker/beat heartbeat state: ``workers`` and ``beat`` -> ``ok`` or a problem.

    Never raises: an unreadable Redis is already reported by the ``redis`` check.
    """
    try:
        return heartbeat.evaluate(heartbeat.read_liveness())
    except Exception:
        return {"workers": "unknown", "beat": "unknown"}


@app.get("/health/ready", tags=["system"], response_model=None)
def readiness() -> JSONResponse:
    """Database / Redis / storage / embedder failures are HTTP 503.

    Worker and beat liveness (Redis heartbeats) are reported as extra keys; when absent the status
    is ``degraded`` but the code stays 200 unless ``QURYLYS_HEALTH_REQUIRE_WORKERS`` is true
    (production), in which case it is 503 too. Qdrant is optional: an outage explicitly
    degrades retrieval without taking unrelated project APIs out of service.
    """
    checks: dict[str, str] = {}
    checks["database"] = database_state()
    checks["redis"] = "ok" if _redis_ok() else "unavailable"
    checks["storage"] = storage_state()
    if _warm_enabled():  # chat configured: not ready while E5 is loading or failed to load
        from qurylys.api.v1.chat import _embedder

        if _embedder().state in ("loading", "failed"):
            checks["embedder"] = _embedder().state
    hard_ok = all(v == "ok" for v in checks.values())
    soft: dict[str, str] = {}
    if hard_ok:  # liveness is only informative when the hard dependencies are up
        soft = _worker_liveness()
    soft_ok = all(v == "ok" for v in soft.values())
    ready = hard_ok and (soft_ok or not get_settings().health_require_workers)
    qdrant = qdrant_state()
    capabilities_ok = qdrant in ("ok", "disabled")
    body = {
        "status": "ok" if (hard_ok and soft_ok and capabilities_ok) else "degraded",
        **checks,
        **soft,
        "qdrant": qdrant,
    }
    return JSONResponse(body, status_code=200 if ready else 503)


__all__ = ["ApiProblem", "app"]
