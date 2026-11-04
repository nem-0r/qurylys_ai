"""Structured logging configuration (JSON in production, console in dev).

Call :func:`configure_logging` once at process start (API lifespan, Celery hooks, scripts).
Both structlog loggers and stdlib loggers (uvicorn, celery, sqlalchemy)
are rendered through one pipeline, so every line is one JSON object on stdout.

Correlation fields travel in :mod:`contextvars`; bind them once and every later log line in that
request/task carries them::

    from qurylys.core.logging import bind_context, clear_context
    bind_context(request_id=rid)                    # HTTP middleware
    bind_context(job_id=str(job.id), document_id=str(doc.id))   # task entry
    ...
    clear_context()                                 # task/request exit

Environment: ``QURYLYS_LOG_JSON`` (1/0, default 1 unless ``QURYLYS_ENV=dev``),
``QURYLYS_LOG_LEVEL`` (default INFO). Secrets are never logged: values of keys that look like
credentials are redacted by :func:`_redact`.
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any

import structlog

CORRELATION_KEYS = ("request_id", "job_id", "document_id", "project_id", "run_id")
_SECRET_HINTS = ("token", "password", "secret", "api_key", "authorization")


def bind_context(**fields: Any) -> None:
    """Attach correlation fields (request_id, job_id, document_id, ...) to every later log line."""
    structlog.contextvars.bind_contextvars(**{k: v for k, v in fields.items() if v is not None})


def clear_context() -> None:
    structlog.contextvars.clear_contextvars()


def _redact(_: Any, __: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    for key in list(event_dict):
        if any(h in key.lower() for h in _SECRET_HINTS):
            event_dict[key] = "***"
    return event_dict


def _want_json() -> bool:
    raw = os.environ.get("QURYLYS_LOG_JSON")
    if raw is not None:
        return raw.strip().lower() in ("1", "true", "yes", "on")
    return os.environ.get("QURYLYS_ENV", "dev") != "dev"


def configure_logging(*, json_logs: bool | None = None, level: str | None = None) -> None:
    """Idempotent: safe to call from several entry points."""
    use_json = _want_json() if json_logs is None else json_logs
    level_name = (level or os.environ.get("QURYLYS_LOG_LEVEL", "INFO")).upper()
    lvl = getattr(logging, level_name, logging.INFO)

    shared: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        _redact,
    ]
    renderer: Any = (
        structlog.processors.JSONRenderer()
        if use_json
        else structlog.dev.ConsoleRenderer(colors=sys.stdout.isatty())
    )

    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,  # stdlib records (uvicorn, celery) get the same fields
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info,
                renderer,
            ],
        )
    )
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(lvl)
    # uvicorn installs its own handlers; route them through the root pipeline instead.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "celery", "celery.app.trace"):
        lg = logging.getLogger(name)
        lg.handlers[:] = []
        lg.propagate = True
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def install_celery_hooks() -> None:
    """Make Celery use this config instead of hijacking the root logger, and bind job context.

    Call once at import time of ``jobs/celery_app.py`` (follow-up, see docs/OPERATIONS.md).
    """
    from celery.signals import setup_logging, task_postrun, task_prerun

    def _setup(**_: Any) -> None:
        configure_logging()

    def _pre(task_id: str | None = None, task: Any = None, **_: Any) -> None:
        bind_context(celery_task_id=task_id, celery_task=getattr(task, "name", None))

    def _post(**_: Any) -> None:
        clear_context()

    setup_logging.connect(_setup, weak=False)
    task_prerun.connect(_pre, weak=False)
    task_postrun.connect(_post, weak=False)
