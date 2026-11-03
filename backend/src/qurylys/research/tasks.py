"""Celery entrypoint: one task = one batch of calls; it re-enqueues itself while work remains.

NOTE: add "qurylys.research.tasks" to `include` in jobs/celery_app.py so workers import it.
The provider/ledger are built by a registered factory, because adapters live in inference/.
"""

import uuid
from collections.abc import Callable

from qurylys.db.session import SessionLocal
from qurylys.inference.base import LedgerWriter, LlmProvider
from qurylys.jobs.celery_app import celery_app
from qurylys.research.ledger import DbLedgerWriter
from qurylys.research.runner import execute_run

ProviderFactory = Callable[[uuid.UUID], LlmProvider]
_provider_factory: ProviderFactory | None = None
BATCH_SIZE = 25


def register_provider_factory(factory: ProviderFactory) -> None:
    """factory(config_id) -> LlmProvider (already wrapped by BudgetGuard for hosted models)."""
    global _provider_factory
    _provider_factory = factory


def _ledger() -> LedgerWriter:
    return DbLedgerWriter(SessionLocal)


@celery_app.task(name="qurylys.research_run_batch")  # type: ignore[untyped-decorator]
def run_batch(run_id: str, batch_size: int = BATCH_SIZE) -> dict[str, object]:
    from qurylys.db.research_models import ExperimentRun

    if _provider_factory is None:
        raise RuntimeError("no provider factory registered for research runs")
    with SessionLocal() as s:
        run = s.get(ExperimentRun, uuid.UUID(run_id))
        if run is None:
            raise ValueError(f"run {run_id} not found")
        config_id = run.config_id
    summary = execute_run(
        SessionLocal,
        uuid.UUID(run_id),
        provider=_provider_factory(config_id),
        ledger=_ledger(),
        max_calls=batch_size,
    )
    if summary.stopped_by == "max_calls" and summary.remaining > 0:
        run_batch.apply_async(args=[run_id, batch_size])
    return {"executed": summary.executed, "remaining": summary.remaining, "status": summary.status}


def enqueue_run(run_id: uuid.UUID) -> None:
    run_batch.delay(str(run_id))
