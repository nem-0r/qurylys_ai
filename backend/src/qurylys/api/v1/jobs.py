import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from qurylys.api.errors import ApiProblem
from qurylys.api.schemas import JobError, JobOut
from qurylys.db.models import JobAttempt, ProcessingJob
from qurylys.db.session import get_db
from qurylys.documents.service import cancel_job

router = APIRouter(tags=["jobs"])


def job_out(db: Session, job: ProcessingJob) -> JobOut:
    count = (
        db.scalar(select(func.count()).select_from(JobAttempt).where(JobAttempt.job_id == job.id))
        or 0
    )
    timings = db.scalar(
        select(JobAttempt.stage_timings)
        .where(JobAttempt.job_id == job.id)
        .order_by(JobAttempt.attempt_no.desc())
        .limit(1)
    )
    error = (
        JobError(category=job.error_category, message=job.error_message)
        if job.error_category or job.error_message
        else None
    )
    return JobOut(
        id=job.id,
        scope=job.scope,
        document_id=job.document_id,
        kind=job.kind,
        status=job.status,
        cancel_requested=job.cancel_requested,
        attempts=count,
        error=error,
        stage_timings=timings,
        created_at=job.created_at,
        finished_at=job.finished_at,
    )


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, db: Annotated[Session, Depends(get_db)]) -> JobOut:
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise ApiProblem(404, "not-found", "Job not found")
    return job_out(db, job)


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
def cancel(job_id: uuid.UUID, db: Annotated[Session, Depends(get_db)]) -> JobOut:
    return job_out(db, cancel_job(db, job_id))
