"""Celery app. Reliability: late acks + reject on worker loss, one task at a time per worker.

Recovery (findings #12/#15): `beat_schedule` runs the sweeper every `sweeper_interval_s`
(default 60 s). It needs a beat process next to the worker:

    uv run celery -A qurylys.jobs.celery_app beat --loglevel=info          # separate process
    uv run celery -A qurylys.jobs.celery_app worker -B --loglevel=info     # solo dev: worker + beat

Without beat, a QUEUED job whose publish failed or a PROCESSING job whose worker died stays
stuck until someone calls `qurylys.sweep_stuck_jobs` manually. Hard limits: the solo pool cannot
enforce `task_time_limit`; the PDF pipeline therefore runs in a supervised child process with
its own wall/CPU/memory limits (jobs/isolation.py).
"""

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
    beat_schedule={
        "sweep-stuck-jobs": {
            "task": "qurylys.sweep_stuck_jobs",
            "schedule": float(get_settings().sweeper_interval_s),
            "options": {"expires": float(get_settings().sweeper_interval_s)},
        },
        "sweep-unindexed-documents": {
            "task": "qurylys.sweep_unindexed_documents",
            "schedule": 300.0,
            "options": {"expires": 300.0},
        },
        "purge-idempotency-records": {
            "task": "qurylys.purge_idempotency_records",
            "schedule": 3600.0,
            "options": {"expires": 3600.0},
        },
    },
)
