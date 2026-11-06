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
import re
import sys
from collections.abc import MutableMapping
from typing import Any

import structlog

CORRELATION_KEYS = ("request_id", "job_id", "document_id", "project_id", "run_id")
_SECRET_HINTS = ("token", "password", "secret", "api_key", "authorization")


class _StdoutHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """Writes to the *current* ``sys.stdout`` (survives pytest capsys / redirection)."""

    def __init__(self) -> None:
        super().__init__(sys.stdout)

    @property
    def stream(self) -> Any:
        return sys.stdout

    @stream.setter
    def stream(self, _value: Any) -> None:
        pass


def bind_context(**fields: Any) -> None:
    """Attach correlation fields (request_id, job_id, document_id, ...) to every later log line."""
    structlog.contextvars.bind_contextvars(**{k: v for k, v in fields.items() if v is not None})


def clear_context() -> None:
    structlog.contextvars.clear_contextvars()


_SCRUBBERS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer ***"),
    (
        re.compile(
            r"(?i)\b((?:[a-z_]*(?:token|password|passwd|secret|api[_-]?key)|authorization)"
            r"[\"']?\s*[:=]\s*[\"']?)(?!\*\*\*)[^\s\"',;&)}\]]+"
        ),
        r"\1***",
    ),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"), "sk-***"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "***@***"),
    # SQLAlchemy / psycopg errors echo bound parameters and conflicting row values
    (
        re.compile(r"\[parameters: .*?\](?=\s*(?:\(Background on this error|$))", re.S),
        "[parameters: ***]",
    ),
    (re.compile(r"(?i)\bKey \([^)]*\)=\([^)]*\)"), "Key (***)=(***)"),
    (
        re.compile(r"(?i)\bDETAIL:\s+Failing row contains \(.*?\)\."),
        "DETAIL: Failing row contains (***).",
    ),
)


def scrub_text(text: str) -> str:
    """Remove credentials / personal data patterns from free text (exception messages, SQL)."""
    for pattern, repl in _SCRUBBERS:
        text = pattern.sub(repl, text)
    return text


def _scrub_value(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return "***"
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, dict):
        return {
            k: (
                "***"
                if isinstance(k, str) and any(h in k.lower() for h in _SECRET_HINTS)
                else _scrub_value(v, depth + 1)
            )
            for k, v in value.items()
        }
    if isinstance(value, list | tuple | set | frozenset):
        return [_scrub_value(v, depth + 1) for v in value]
    if isinstance(value, BaseException):
        return f"{type(value).__name__}: {scrub_text(str(value))}"
    return value


def _redact(_: Any, __: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    """Redact by key name at any depth and scrub credential/PII patterns inside string values."""
    for key in list(event_dict):
        if any(h in key.lower() for h in _SECRET_HINTS):
            event_dict[key] = "***"
        elif key != "exc_info":
            event_dict[key] = _scrub_value(event_dict[key])
    return event_dict


def _scrub_exception_text(
    _: Any, __: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """After ``format_exc_info``: scrub the rendered traceback (it embeds exception messages)."""
    for key in ("exception", "stack"):
        if isinstance(event_dict.get(key), str):
            event_dict[key] = scrub_text(event_dict[key])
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

    handler = _StdoutHandler()
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,  # stdlib records (uvicorn, celery) get the same fields
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info,
                _scrub_exception_text,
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


_TASK_T0: dict[str, float] = {}
_HOOKS_INSTALLED = False


def current_request_id() -> str | None:
    value = structlog.contextvars.get_contextvars().get("request_id")
    return str(value) if value else None


def install_celery_hooks() -> None:
    """Wire Celery into this logging/metrics setup. Idempotent; called at import of celery_app.

    * ``setup_logging`` / ``beat_init`` / ``worker_process_init`` -> :func:`configure_logging`
      (Celery must not hijack the root logger; ``worker_hijack_root_logger=False`` is set too).
    * ``before_task_publish`` copies the bound ``request_id`` into the message headers, so the
      worker rebinds it: one id follows request -> job -> model call.
    * ``task_prerun`` binds ``celery_task_id``/``celery_task``/``request_id`` (task bodies bind
      ``job_id``/``document_id``/``run_id`` themselves); ``task_postrun`` logs one
      ``task.finished`` line with runtime, state and (for small results) the result, which is how
      sweeper / reconciler counts reach the logs, and observes ``qurylys_celery_task_seconds``.
    * ``worker_ready`` starts the Redis heartbeat thread (core/heartbeat.py).
    """
    global _HOOKS_INSTALLED
    if _HOOKS_INSTALLED:
        return
    _HOOKS_INSTALLED = True

    import time

    from celery.signals import (
        beat_init,
        before_task_publish,
        setup_logging,
        task_failure,
        task_postrun,
        task_prerun,
        worker_process_init,
        worker_ready,
        worker_shutdown,
    )

    from qurylys.core import heartbeat, telemetry

    log = structlog.get_logger("qurylys.celery")
    stops: list[Any] = []

    def _setup(**_: Any) -> None:
        configure_logging()

    def _publish(headers: dict[str, Any] | None = None, **_: Any) -> None:
        rid = current_request_id()
        if rid and headers is not None:
            headers.setdefault("request_id", rid)

    def _pre(task_id: str | None = None, task: Any = None, **_: Any) -> None:
        if task_id:
            _TASK_T0[task_id] = time.monotonic()
        request = getattr(task, "request", None)
        bind_context(
            celery_task_id=task_id,
            celery_task=getattr(task, "name", None),
            request_id=getattr(request, "request_id", None),
        )

    def _post(
        task_id: str | None = None,
        task: Any = None,
        retval: Any = None,
        state: str | None = None,
        **_: Any,
    ) -> None:
        t0 = _TASK_T0.pop(task_id, None) if task_id else None
        runtime = None if t0 is None else round(time.monotonic() - t0, 3)
        name = getattr(task, "name", "unknown")
        fields: dict[str, Any] = {"task": name, "state": state, "runtime_s": runtime}
        if isinstance(retval, int | float | str | bool) or (
            isinstance(retval, dict | list) and len(str(retval)) <= 500
        ):
            fields["result"] = retval
        (log.debug if name == "qurylys.heartbeat" else log.info)("task.finished", **fields)
        if runtime is not None:
            telemetry.observe(
                "qurylys_celery_task_seconds", runtime, {"task": name, "state": state or "?"}
            )
        clear_context()

    def _failure(
        task_id: str | None = None, exception: BaseException | None = None, **_: Any
    ) -> None:
        # classification only: exception text can carry customer data / SQL parameters
        log.error("task.failed", error_type=type(exception).__name__)

    def _ready(sender: Any = None, **_: Any) -> None:
        try:
            queues = [q.name for q in sender.task_consumer.queues]
        except Exception:
            queues = []
        host = str(getattr(sender, "hostname", "") or "") or None
        stops.append(heartbeat.start_worker_heartbeat(host, queues))
        log.info("worker.ready", queues=queues)

    def _shutdown(**_: Any) -> None:
        for ev in stops:
            ev.set()

    setup_logging.connect(_setup, weak=False)
    beat_init.connect(_setup, weak=False)
    worker_process_init.connect(_setup, weak=False)
    before_task_publish.connect(_publish, weak=False)
    task_prerun.connect(_pre, weak=False)
    task_postrun.connect(_post, weak=False)
    task_failure.connect(_failure, weak=False)
    worker_ready.connect(_ready, weak=False)
    worker_shutdown.connect(_shutdown, weak=False)
