"""Celery app. Reliability: late acks + reject on worker loss, one task at a time per worker.

Recovery (findings #12/#15): `beat_schedule` runs the sweeper every `sweeper_interval_s`
(default 60 s). It needs a beat process next to the worker:

    uv run celery -A qurylys.jobs.celery_app beat --loglevel=info          # separate process
    uv run celery -A qurylys.jobs.celery_app worker -B --loglevel=info     # solo dev: worker + beat

Without beat, a QUEUED job whose publish failed or a PROCESSING job whose worker died stays
stuck until someone calls `qurylys.sweep_stuck_jobs` manually. Hard limits: the solo pool cannot
enforce `task_time_limit`; the PDF pipeline therefore runs in a supervised child process with
its own wall/CPU/memory limits (jobs/isolation.py).

Queues (finding #8): heavy work must never delay recovery. `control` carries the fast sweepers,
reconcilers, purge and heartbeat; `pipeline` the PDF pipeline (OCR); `index` the E5 embedding;
`research` the LLM batches. Run the control queue in its own tiny worker process
(`make worker-control`); `make worker` consumes all queues in one process for solo dev.
"""

from celery import Celery
from kombu import Queue  # type: ignore[attr-defined,unused-ignore]

from qurylys.core.config import get_settings
from qurylys.core.logging import install_celery_hooks

install_celery_hooks()

QUEUE_CONTROL = "control"
QUEUE_PIPELINE = "pipeline"
QUEUE_INDEX = "index"
QUEUE_RESEARCH = "research"
ALL_QUEUES = (QUEUE_CONTROL, QUEUE_PIPELINE, QUEUE_INDEX, QUEUE_RESEARCH)
HEAVY_QUEUES = (QUEUE_PIPELINE, QUEUE_INDEX, QUEUE_RESEARCH)

TASK_ROUTES: dict[str, dict[str, str]] = {
    "qurylys.process_document": {"queue": QUEUE_PIPELINE},
    "qurylys.index_document": {"queue": QUEUE_INDEX},
    "qurylys.research_run_batch": {"queue": QUEUE_RESEARCH},
    # LLM-bound (optional model analysis) and interactive: not the OCR queue, not control
    "qurylys.review_start": {"queue": QUEUE_RESEARCH},
    "qurylys.sweep_stuck_jobs": {"queue": QUEUE_CONTROL},
    "qurylys.sweep_unindexed_documents": {"queue": QUEUE_CONTROL},
    "qurylys.purge_idempotency_records": {"queue": QUEUE_CONTROL},
    "qurylys.research_reconcile": {"queue": QUEUE_CONTROL},
    "qurylys.heartbeat": {"queue": QUEUE_CONTROL},
}

celery_app = Celery(
    "qurylys",
    broker=get_settings().redis_url,
    include=["qurylys.jobs.tasks", "qurylys.research.tasks"],
)
celery_app.conf.update(
    task_queues=[Queue(q) for q in ALL_QUEUES],  # type: ignore[no-untyped-call]
    task_default_queue=QUEUE_CONTROL,  # anything unrouted is assumed cheap; routes are explicit
    task_routes=TASK_ROUTES,
    worker_hijack_root_logger=False,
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
        "heartbeat": {
            "task": "qurylys.heartbeat",
            "schedule": float(get_settings().beat_heartbeat_interval_s),
            "options": {"expires": float(get_settings().beat_heartbeat_interval_s)},
        },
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

# Every beat entry is a control task: pin the queue explicitly so a routing mistake cannot put a
# sweeper behind a 20-minute OCR job.
for _entry in celery_app.conf.beat_schedule.values():
    _entry.setdefault("options", {})["queue"] = QUEUE_CONTROL
