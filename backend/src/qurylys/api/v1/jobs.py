import uuid
from collections.abc import Sequence
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from qurylys.api.errors import ApiProblem
from qurylys.api.schemas import JobError, JobOut, JobStageOut
from qurylys.db.models import STAGE_NAMES, JobAttempt, JobStage, ProcessingJob
from qurylys.db.session import get_db
from qurylys.documents.service import cancel_job

router = APIRouter(tags=["jobs"])


def jobs_out(db: Session, jobs: Sequence[ProcessingJob]) -> list[JobOut]:
    """Serialize latest-attempt facts in three batched queries, independent of job count."""
    ids = [j.id for j in jobs]
    counts: dict[uuid.UUID, int] = {}
    latest_numbers: dict[uuid.UUID, int] = {}
    timings: dict[uuid.UUID, dict[str, Any] | None] = {}
    stages: dict[uuid.UUID, list[JobStageOut]] = {}
    if ids:
        for job_id, count, latest_number in db.execute(
            select(JobAttempt.job_id, func.count(), func.max(JobAttempt.attempt_no))
            .where(JobAttempt.job_id.in_(ids))
            .group_by(JobAttempt.job_id)
        ):
            counts[job_id] = count
            latest_numbers[job_id] = latest_number
        # Bind both following reads to the same observed latest attempt. A concurrent
        # retry must not mix an older attempt number/timings with newer stage rows.
        latest_pairs = list(latest_numbers.items())
        for job_id, stage_timings in db.execute(
            select(JobAttempt.job_id, JobAttempt.stage_timings).where(
                tuple_(JobAttempt.job_id, JobAttempt.attempt_no).in_(latest_pairs)
            )
        ):
            timings[job_id] = stage_timings
        for row in db.scalars(
            select(JobStage).where(tuple_(JobStage.job_id, JobStage.attempt_no).in_(latest_pairs))
        ):
            stages.setdefault(row.job_id, []).append(
                JobStageOut(
                    stage=row.stage,
                    status=row.status,
                    duration_ms=row.duration_ms
                    if row.duration_ms is None or row.duration_ms >= 0
                    else None,
                    # Raw error_code/error_detail may carry provider/native input.
                    error_code="stage_failed" if row.status == "failed" else None,
                )
            )
        order = {name: position for position, name in enumerate(STAGE_NAMES)}
        for rows in stages.values():
            rows.sort(key=lambda row: order.get(row.stage, len(order)))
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
                latest_attempt_no=latest_numbers.get(job.id),
                stages=stages.get(job.id, []),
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
