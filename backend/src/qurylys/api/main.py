"""FastAPI application entrypoint."""

from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from qurylys import __version__
from qurylys.db.session import engine

app = FastAPI(title="Qurylys AI", version=__version__)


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
