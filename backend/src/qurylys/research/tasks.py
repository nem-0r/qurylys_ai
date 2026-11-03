"""Celery entrypoint: one task = one batch of calls; it re-enqueues itself while work remains.

NOTE: add "qurylys.research.tasks" to `include` in jobs/celery_app.py so workers import it.
Without an explicitly registered factory the worker uses the production factory
(`providers.default_factory`), so a normally started worker can execute API-enqueued runs.
Per-call seeds and parameters come from the frozen config via the runner's provider factory.
"""

import uuid
from collections.abc import Callable

import qurylys.db.models  # noqa: F401  (full metadata: research tables reference product tables)
from qurylys.db.session import SessionLocal
from qurylys.inference.base import LedgerWriter
from qurylys.jobs.celery_app import celery_app
from qurylys.research.ledger import DbLedgerWriter
from qurylys.research.providers import ProviderFactory, default_factory
from qurylys.research.runner import RunnerSettings, RunSummary, execute_run

ConfigProviderFactory = Callable[[uuid.UUID], ProviderFactory]
_provider_factory: ConfigProviderFactory | None = None
BATCH_SIZE = 25
LEASE_MARGIN_S = 60.0


def register_provider_factory(factory: ConfigProviderFactory | None) -> None:
    """factory(config_id) -> provider factory (ModelConfig -> provider). None = production."""
    global _provider_factory
    _provider_factory = factory


def get_provider_factory() -> ConfigProviderFactory:
    return _provider_factory if _provider_factory is not None else default_factory(SessionLocal)


def _ledger() -> LedgerWriter:
    return DbLedgerWriter(SessionLocal)


def continuation_countdown(summary: RunSummary, settings: RunnerSettings) -> float | None:
    """When to run the next batch: now (more pending work), after the claim lease expires
    (only unfinished claims of dead workers remain), or never (run stopped / done)."""
    if summary.status != "in_progress":
        return None
    if summary.stopped_by == "max_calls" and summary.remaining > 0:
        return 0.0
    if summary.stopped_by is None and summary.pending == 0 and summary.started > 0:
        return settings.orphan_timeout_s + LEASE_MARGIN_S
    return None


@celery_app.task(name="qurylys.research_run_batch")  # type: ignore[untyped-decorator]
def run_batch(run_id: str, batch_size: int = BATCH_SIZE) -> dict[str, object]:
    from qurylys.db.research_models import ExperimentRun

    with SessionLocal() as s:
        run = s.get(ExperimentRun, uuid.UUID(run_id))
        if run is None:
            raise ValueError(f"run {run_id} not found")
        config_id = run.config_id
    settings = RunnerSettings()
    summary = execute_run(
        SessionLocal,
        uuid.UUID(run_id),
        provider_factory=get_provider_factory()(config_id),
        ledger=_ledger(),
        settings=settings,
        max_calls=batch_size,
    )
    countdown = continuation_countdown(summary, settings)
    if countdown is not None:
        run_batch.apply_async(args=[run_id, batch_size], countdown=countdown)
    return {"executed": summary.executed, "remaining": summary.remaining, "status": summary.status}


def enqueue_run(run_id: uuid.UUID) -> None:
    run_batch.delay(str(run_id))
