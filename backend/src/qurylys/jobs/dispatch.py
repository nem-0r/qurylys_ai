"""Enqueue side (API process). Separate from tasks so tests can replace it."""

import uuid
from typing import Protocol


class Enqueuer(Protocol):
    def __call__(self, job_id: uuid.UUID) -> None: ...


def enqueue_process_document(job_id: uuid.UUID) -> None:
    from qurylys.jobs.tasks import process_document

    # task_id = job_id makes duplicate enqueues visible in the broker.
    process_document.apply_async(args=[str(job_id)], task_id=str(job_id))


def enqueue_index_document(document_id: uuid.UUID, run_id: uuid.UUID) -> None:
    from qurylys.jobs.tasks import index_document_task

    index_document_task.apply_async(args=[str(document_id), str(run_id)])


def enqueue_review_start(session_id: uuid.UUID) -> None:
    from qurylys.jobs.tasks import review_start_task

    # task_id = session_id: a duplicate publish of the same session is visible in the broker.
    review_start_task.apply_async(args=[str(session_id)], task_id=str(session_id))
