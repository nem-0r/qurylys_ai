"""Product generation selection shared by readers; stored attempts are not publications."""

from uuid import UUID

from sqlalchemy import Select, SQLColumnExpression, select

from qurylys.db.models import Document, ProcessingJob


def published_run_query(
    document_id: UUID | SQLColumnExpression[UUID],
) -> Select[UUID | None]:
    """Newest non-NULL job pointer, including while a newer job has no result.

    Never fall back to a detached ExtractionRun. Correlate only Document when used
    in a sweep's scalar subquery, retaining the inner ProcessingJob FROM clause.
    This is selection, not locking or proof that a pointer's data is well formed.
    """
    return (
        select(ProcessingJob.current_run_id)
        .where(ProcessingJob.document_id == document_id, ProcessingJob.current_run_id.is_not(None))
        .order_by(ProcessingJob.created_at.desc(), ProcessingJob.id.desc())
        .limit(1)
        .correlate(Document)
    )
