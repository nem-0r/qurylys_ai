"""Enqueue side (API process). Separate from tasks so tests can replace it."""

import uuid
from typing import Protocol


class Enqueuer(Protocol):
    def __call__(self, job_id: uuid.UUID) -> None: ...


def enqueue_process_document(job_id: uuid.UUID) -> None:
    from qurylys.jobs.tasks import process_document

    # task_id = job_id makes duplicate enqueues visible in the broker.
    process_document.apply_async(args=[str(job_id)], task_id=str(job_id))
