"""Current-state admission for registered vision evidence; no extraction writes yet."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, DecimalException
from uuid import UUID

from sqlalchemy import select, true
from sqlalchemy.orm import Session, selectinload, sessionmaker

from qurylys.db.models import (
    Document,
    ExtractedField,
    ExtractionRun,
    FieldEvidence,
    FieldReview,
    JobAttempt,
    ProcessingJob,
    Project,
)
from qurylys.db.project_inputs import lock_project_inputs
from qurylys.db.published_runs import published_run_query
from qurylys.extraction.models import Evidence, FieldStatus
from qurylys.extraction.models import ExtractedField as FieldSnapshot
from qurylys.extraction.vision.source import MAX_SOURCE_BYTES, PreparedVision, VisionSource
from qurylys.extraction.vision.stage import FIELD_TYPES, VisionValidation
from qurylys.inference.base import ModelConfig
from qurylys.jobs.vision_reference import read_registered_vision_attempt
from qurylys.storage.base import Storage


def _lock_vision_owner(session: Session, source: VisionSource) -> None:
    """Fence a bound worker while retaining job -> attempt locks until commit.

    The project input lock must already be held. This is not dispatch permission:
    no public job method or model opt-in is introduced by accepting these identities.
    A new owning job must still have no publication of its own.
    """
    if source.owner_job_id is None:
        return
    job = session.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.id == source.owner_job_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        job is None
        or job.document_id != source.document_id
        or job.scope != "document"
        or job.kind != "reprocess"
        or job.status != "PROCESSING"
        or job.cancel_requested is not False
        or job.current_run_id is not None
    ):
        raise ValueError("vision owning job mismatch")
    attempt = session.scalar(
        select(JobAttempt)
        .where(JobAttempt.job_id == job.id)
        .order_by(JobAttempt.attempt_no.desc())
        .limit(1)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        attempt is None
        or attempt.id != source.owner_attempt_id
        or attempt.job_id != job.id
        or attempt.status != "running"
        or attempt.lease_expires_at is None
        or attempt.lease_expires_at.tzinfo is None
        or attempt.lease_expires_at <= datetime.now(UTC)
    ):
        raise ValueError("vision owning attempt mismatch")


def _matches_evidence(
    row: ExtractedField, snapshot: FieldSnapshot, document_id: UUID | None
) -> bool:
    evidence = snapshot.evidence
    if evidence is None:
        expected = "unlocated" if snapshot.status == FieldStatus.FOUND else "not_applicable"
        return row.evidence_status == expected and not row.evidence
    if snapshot.status != FieldStatus.FOUND or row.evidence_status != "located":
        return False
    if len(row.evidence) != 1:
        return False
    stored = row.evidence[0]
    page = stored.page
    if (
        page is None
        or (document_id is not None and page.document_id != document_id)
        or page.page_no != evidence.page_no
        or stored.source != evidence.source
        or stored.text_span != evidence.text_span
        or stored.char_start != evidence.char_start
        or stored.char_end != evidence.char_end
        or stored.bbox is None
        or len(stored.bbox) != 4
    ):
        return False
    # PostgreSQL NUMERIC(10, 2) rounds ties away from zero. Compare at the
    # persisted precision, without allowing arbitrary geometric tolerances.
    try:
        expected_numbers = tuple(
            Decimal(str(n)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            for n in (*evidence.bbox, evidence.page_width, evidence.page_height)
        )
        actual = (*stored.bbox, page.width, page.height)
        return all(n.is_finite() for n in expected_numbers) and actual == expected_numbers
    except (DecimalException, ValueError):
        return False


def _matches(
    row: ExtractedField, snapshot: FieldSnapshot, *, document_id: UUID | None = None
) -> bool:
    """Compare persisted prediction inputs, never treat missing rows as not_found.

    Reason/normalized_candidate are not persisted by the ordinary job adapter. They
    do not grant missingness here; the DB's not_applicable marker and NULL values do.
    """
    normalized: object = row.normalized_value
    if normalized is not None and row.value_type in ("party", "deadline"):
        try:
            normalized = json.loads(str(normalized))
        except ValueError:
            return False
    found = snapshot.status == FieldStatus.FOUND
    if (
        row.value_type != snapshot.value_type
        or row.method != snapshot.method
        or row.raw_value != snapshot.raw_value
        or normalized != snapshot.normalized_value
        or row.rule_id != snapshot.rule_id
        or tuple(row.flags or ()) != snapshot.flags
        or (row.evidence_status != "not_applicable") != found
        or not _matches_evidence(row, snapshot, document_id)
    ):
        return False
    if not found:
        return all(
            value is None
            for value in (
                row.raw_value,
                row.normalized_value,
                row.normalized_decimal,
                row.normalized_date,
            )
        )
    if row.value_type == "decimal":
        return row.normalized_date is None and row.normalized_decimal == Decimal(
            str(snapshot.normalized_value)
        )
    if row.value_type == "date":
        return (
            row.normalized_decimal is None
            and row.normalized_date is not None
            and row.normalized_date.isoformat() == normalized
        )
    return row.normalized_decimal is None and row.normalized_date is None


def snapshot_vision_fields(
    rows: Sequence[ExtractedField], *, document_id: UUID, generation_id: UUID
) -> tuple[FieldSnapshot, ...]:
    """Copy eagerly loaded persisted predictions, including prior LLM/VLM fields.

    This does not certify freshness, apply reviews, infer absent rows or authorize
    publication. Callers must obtain rows under the current-state transaction guard.
    Independent text/OCR evidence is preserved; a model's region alone is not evidence.
    Unsupported supplementary fields are omitted. Malformed supported inputs refuse
    as a group rather than silently turning them into eligible missing fields.
    """
    result: list[FieldSnapshot] = []
    seen: set[str] = set()
    try:
        for row in rows:
            if row.extraction_run_id != generation_id:
                raise ValueError
            if row.field_name not in FIELD_TYPES:
                continue
            if row.field_name in seen or row.value_type != FIELD_TYPES[row.field_name]:
                raise ValueError
            seen.add(row.field_name)
            found = row.evidence_status in ("located", "unlocated")
            if not found and row.evidence_status != "not_applicable":
                raise ValueError
            normalized: object = row.normalized_value
            if normalized is not None and row.value_type in ("party", "deadline"):
                normalized = json.loads(str(normalized))
                if not isinstance(normalized, dict):
                    raise ValueError
            if found and (row.raw_value is None or normalized is None):
                raise ValueError
            evidence = None
            if row.evidence_status == "located":
                if len(row.evidence) != 1:
                    raise ValueError
                stored = row.evidence[0]
                page = stored.page
                if page is None or page.document_id != document_id:
                    raise ValueError
                evidence = Evidence.model_validate(
                    {
                        "page_no": page.page_no,
                        "page_width": page.width,
                        "page_height": page.height,
                        "bbox": stored.bbox,
                        "text_span": stored.text_span,
                        "char_start": stored.char_start,
                        "char_end": stored.char_end,
                        "source": stored.source,
                    }
                )
            snapshot = FieldSnapshot.model_validate(
                {
                    "field_name": row.field_name,
                    "value_type": row.value_type,
                    "status": "found" if found else "not_found",
                    "raw_value": row.raw_value,
                    "normalized_value": normalized,
                    "method": row.method,
                    "rule_id": row.rule_id,
                    "flags": tuple(row.flags or ()),
                    "evidence": evidence,
                }
            )
            if not _matches(row, snapshot, document_id=document_id):
                raise ValueError
            result.append(snapshot)
    except (ValueError, TypeError, DecimalException):
        # Do not embed Pydantic input values, source text or raw JSON in failures.
        raise ValueError("vision persisted fields mismatch") from None
    return tuple(result)


@contextmanager
def guard_current_vision_inputs(
    session_factory: sessionmaker[Session],
    storage: Storage,
    *,
    source: VisionSource,
    current: Sequence[FieldSnapshot],
) -> Iterator[Session]:
    """Retain fresh source/owner/field locks through an admission transaction.

    No HTTP or artifact read occurs here. A pre-dispatch caller may append its
    permanent invocation claim inside this transaction, then release all locks
    before HTTP. Publication must reacquire and repeat every freshness check.
    Never commit/rollback within the body or keep this session after exit.
    """
    with session_factory.begin() as session:
        # A waiting advisory SELECT under REPEATABLE READ may fix an old snapshot
        # before the previous publisher commits. Subsequent reads must see that commit.
        connection = session.connection()
        if (
            connection.dialect.name != "postgresql"
            or connection.get_isolation_level() != "READ COMMITTED"
        ):
            raise ValueError("vision admission requires PostgreSQL READ COMMITTED")
        lock_project_inputs(session, source.project_id)
        # Match ordinary publication/sweeper's job-before-attempt lock order,
        # before taking the document lock. Cancellation cannot pass this fence.
        _lock_vision_owner(session, source)
        # populate_existing defeats stale identities even with an unusual factory.
        project = session.scalar(
            select(Project)
            .where(Project.id == source.project_id)
            # Validation flushes its run (project FK KEY SHARE) before taking the
            # input advisory lock. FOR UPDATE here would invert those dependencies
            # and deadlock. NO KEY UPDATE still fences archive/settings mutations.
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
        document = session.scalar(
            select(Document)
            .where(Document.id == source.document_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if (
            project is None
            or project.archived_at is not None
            or document is None
            or document.project_id != source.project_id
            or document.sha256 != source.original_sha256
            or document.doc_type != "contract"
            or document.status != "PROCESSED"
        ):
            raise ValueError("vision current document mismatch")
        run = session.scalar(
            select(ExtractionRun)
            .where(ExtractionRun.document_id == document.id)
            .order_by(ExtractionRun.created_at.desc(), ExtractionRun.id.desc())
            .limit(1)
            .execution_options(populate_existing=True)
        )
        if (
            run is None
            or run.id != source.generation_id
            or run.status not in ("completed", "partial")
        ):
            raise ValueError("vision current generation mismatch")
        # Analyzer, validation and assistant read the newest job's non-NULL
        # publication pointer. A detached/latest ExtractionRun alone cannot grant
        # admission: it may never have become the product's visible prediction.
        # Keep the newest-run check above as well, until all consumers agree on
        # one publication contract. Do not silently repair pointers here.
        published_run_id = session.scalar(published_run_query(document.id))
        if published_run_id != run.id:
            raise ValueError("vision published generation mismatch")
        active = session.scalar(
            select(ProcessingJob.id)
            .where(
                ProcessingJob.document_id == document.id,
                ProcessingJob.status.in_(("PENDING", "QUEUED", "PROCESSING", "RETRYING")),
                ProcessingJob.id != source.owner_job_id
                if source.owner_job_id is not None
                else true(),
            )
            .limit(1)
        )
        if active is not None:
            raise ValueError("vision processing still active")
        reviewed = session.scalar(
            select(FieldReview.id)
            .where(FieldReview.document_id == document.id, FieldReview.field_name.in_(FIELD_TYPES))
            .limit(1)
        )
        if reviewed is not None:
            raise ValueError("vision reviewed fields require explicit handling")
        rows = list(
            session.scalars(
                select(ExtractedField)
                .where(
                    ExtractedField.extraction_run_id == run.id,
                    ExtractedField.field_name.in_(FIELD_TYPES),
                )
                .options(selectinload(ExtractedField.evidence).selectinload(FieldEvidence.page))
                .execution_options(populate_existing=True)
            )
        )
        # Validate the whole persisted set before comparing with caller inputs;
        # found LLM/VLM predictions stay found, never eligible fallback targets.
        try:
            snapshot_vision_fields(rows, document_id=document.id, generation_id=run.id)
        except ValueError:
            raise ValueError("vision current fields mismatch") from None
        snapshots = {f.field_name: f for f in current if f.field_name in FIELD_TYPES}
        if (
            len(snapshots) != len([f for f in current if f.field_name in FIELD_TYPES])
            or len(rows) != len(snapshots)
            or {r.field_name for r in rows} != set(snapshots)
            or any(
                not _matches(row, snapshots[row.field_name], document_id=document.id)
                for row in rows
            )
        ):
            raise ValueError("vision current fields mismatch")
        # The DB hash alone cannot certify the bytes still at the original key.
        with storage.open("originals", document.storage_key) as original:
            content = original.read(MAX_SOURCE_BYTES + 1)
        if (
            len(content) > MAX_SOURCE_BYTES
            or len(content) != document.size_bytes
            or hashlib.sha256(content).hexdigest() != source.original_sha256
        ):
            raise ValueError("vision current original mismatch")
        yield session


@contextmanager
def guard_current_vision_attempt(
    session_factory: sessionmaker[Session],
    storage: Storage,
    attempt_id: UUID,
    *,
    prepared: PreparedVision,
    source: VisionSource,
    current: Sequence[FieldSnapshot],
    config: ModelConfig,
) -> Iterator[tuple[Session, VisionValidation]]:
    """Own a transaction and retain the shared input lock throughout its caller body.

    This is admission for a future post-extraction publisher, not publication itself.
    No provider/HTTP or extraction write occurs here. Use a fresh session factory;
    never commit/rollback within the body or keep candidates for later publication.
    Reviews, uploads and ordinary extraction publication share the project lock.
    Unknown/changed inputs fail closed before artifact reads. All existing reviews
    on supported fields refuse admission, including rejection and historical reviews.
    Unbound active processing refuses. A bound reprocess owner is checked under
    job/attempt locks; dispatch, reviewed-field handling and publication are separate.
    """
    if not isinstance(attempt_id, UUID):
        raise ValueError("invalid vision attempt identity")
    with guard_current_vision_inputs(
        session_factory, storage, source=source, current=current
    ) as session:
        validation = read_registered_vision_attempt(
            session,
            storage,
            attempt_id,
            prepared=prepared,
            source=source,
            current=current,
            config=config,
        )
        if validation.error is not None:
            raise ValueError("vision attempt validation refused")
        yield session, validation
