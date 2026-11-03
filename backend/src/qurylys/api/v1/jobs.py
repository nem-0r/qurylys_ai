import uuid
from collections.abc import Sequence
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from qurylys.api.errors import ApiProblem
from qurylys.api.schemas import JobError, JobOut
from qurylys.db.models import JobAttempt, ProcessingJob
from qurylys.db.session import get_db
from qurylys.documents.service import cancel_job

router = APIRouter(tags=["jobs"])


def jobs_out(db: Session, jobs: Sequence[ProcessingJob]) -> list[JobOut]:
    """Serialize many jobs with two aggregate queries instead of two per job."""
    ids = [j.id for j in jobs]
    counts: dict[uuid.UUID, int] = {}
    timings: dict[uuid.UUID, dict[str, Any] | None] = {}
    if ids:
        counts = {
            job_id: n
            for job_id, n in db.execute(
                select(JobAttempt.job_id, func.count())
                .where(JobAttempt.job_id.in_(ids))
                .group_by(JobAttempt.job_id)
            )
        }
        for job_id, stage_timings in db.execute(
            select(JobAttempt.job_id, JobAttempt.stage_timings)
            .where(JobAttempt.job_id.in_(ids))
            .order_by(JobAttempt.job_id, JobAttempt.attempt_no.desc())
        ):
            timings.setdefault(job_id, stage_timings)  # first row per job = latest attempt
    out: list[JobOut] = []
    for job in jobs:
        error = (
            JobError(category=job.error_category, message=job.error_message)
            if job.error_category or job.error_message
            else None
        )
        out.append(
            JobOut(
                id=job.id,
                scope=job.scope,
                document_id=job.document_id,
                kind=job.kind,
                status=job.status,
                cancel_requested=job.cancel_requested,
                attempts=counts.get(job.id, 0),
                error=error,
                stage_timings=timings.get(job.id),
                created_at=job.created_at,
                finished_at=job.finished_at,
            )
        )
    return out


def job_out(db: Session, job: ProcessingJob) -> JobOut:
    return jobs_out(db, [job])[0]


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, db: Annotated[Session, Depends(get_db)]) -> JobOut:
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise ApiProblem(404, "not-found", "Job not found")
    return job_out(db, job)


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
def cancel(job_id: uuid.UUID, db: Annotated[Session, Depends(get_db)]) -> JobOut:
    return job_out(db, cancel_job(db, job_id))
