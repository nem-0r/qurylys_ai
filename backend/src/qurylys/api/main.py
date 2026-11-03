"""FastAPI application entrypoint."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from qurylys import __version__
from qurylys.api.errors import ApiProblem, install_error_handlers
from qurylys.api.upload_limit import UploadSizeLimitMiddleware
from qurylys.api.v1 import chat, documents, jobs, projects, research
from qurylys.core.config import get_settings
from qurylys.db.session import engine

app = FastAPI(title="Qurylys AI", version=__version__)
# Added before the request-id middleware so that one stays outermost and tags 413 responses.
app.add_middleware(UploadSizeLimitMiddleware)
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


@app.get("/health/ready", tags=["system"])
def readiness() -> dict[str, str]:
    """Readiness: dependencies reachable. Used by docker/k8s probes."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return {"status": "degraded", "database": "unavailable"}
    return {"status": "ok", "database": "ok"}


__all__ = ["ApiProblem", "app"]
