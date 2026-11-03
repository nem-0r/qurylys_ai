"""Celery app. Reliability: late acks + reject on worker loss, one task at a time per worker."""

from celery import Celery

from qurylys.core.config import get_settings

celery_app = Celery(
    "qurylys",
    broker=get_settings().redis_url,
    include=["qurylys.jobs.tasks", "qurylys.research.tasks"],
)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_time_limit=1800,
    task_soft_time_limit=1500,
    broker_transport_options={"visibility_timeout": 3600},  # > task_time_limit
    task_serializer="json",
    accept_content=["json"],
    broker_connection_retry_on_startup=True,
    # Prefork children are not initialised correctly on macOS (fast_trace_task `_loc` empty →
    # "expected 3, got 0"). One solo process also fits the 8 GB dev envelope; scale out by
    # running more worker processes, not prefork children. Override with `--pool` if needed.
    worker_pool="solo",
)
