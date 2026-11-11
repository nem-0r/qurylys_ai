"""Product annotation & evaluation tables (docs: .orchestrator/ANNOTATION_SPEC.md).

Separate from the research gold tables (``gold_label`` etc.): product documents, never mixed
with Path A/B research data. ``annotation_label`` and ``annotation_score_run`` are append-only
(DB trigger from migration 0016 rejects UPDATE/DELETE); corrections add rows via supersedes_id.
Enums are text + CHECK; PKs are app-generated UUIDv7.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from qurylys.db.ids import new_id
from qurylys.db.session import Base

ANNOTATION_SCHEMAS = ("contract_v1", "boq_v1")
ANNOTATION_MODES = ("blind", "assisted")
ANNOTATION_TASK_STATUSES = ("open", "closed")
ANNOTATION_ROLES = ("A", "B")
ANNOTATION_LABEL_ROLES = ("A", "B", "adjudicator")
ANNOTATION_FLAGS = ("value", "not_present", "ambiguous")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=new_id)


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class AnnotationTask(Base):
    __tablename__ = "annotation_task"
    __table_args__ = (
        CheckConstraint(_in("schema", ANNOTATION_SCHEMAS), name="schema"),
        CheckConstraint(_in("mode", ANNOTATION_MODES), name="mode"),
        CheckConstraint(_in("status", ANNOTATION_TASK_STATUSES), name="status"),
        CheckConstraint("boq_sample_pages BETWEEN 1 AND 20", name="boq_sample_pages"),
        CheckConstraint("annotators_required IN (1, 2)", name="annotators_required"),
        Index("ix_annotation_task_project_id_created_at", "project_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = _pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id"))
    name: Mapped[str] = mapped_column(Text)
    schema: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(Text)
    guideline_version: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="open", server_default="open")
    boq_sample_pages: Mapped[int] = mapped_column(Integer, default=2, server_default="2")
    annotators_required: Mapped[int] = mapped_column(Integer, default=2, server_default="2")
    created_at: Mapped[datetime] = _now()


class AnnotationTaskDocument(Base):
    """Frozen document set of a task (+ the deterministic BoQ page sample, fixed at creation)."""

    __tablename__ = "annotation_task_document"
    __table_args__ = (
        UniqueConstraint("task_id", "document_id", name="uq_annotation_task_document_task_doc"),
        Index("ix_annotation_task_document_document_id", "document_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("annotation_task.id"))
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document.id"))
    sampled_pages: Mapped[list[int] | None] = mapped_column(ARRAY(Integer))
    created_at: Mapped[datetime] = _now()


class AnnotationAssignment(Base):
    __tablename__ = "annotation_assignment"
    __table_args__ = (
        CheckConstraint(_in("role", ANNOTATION_ROLES), name="role"),
        CheckConstraint("btrim(annotator) <> ''", name="annotator_nonblank"),
        UniqueConstraint("task_id", "document_id", "role", name="uq_annotation_assignment_role"),
        UniqueConstraint(
            "task_id", "document_id", "annotator", name="uq_annotation_assignment_annotator"
        ),
        Index("ix_annotation_assignment_task_id_document_id", "task_id", "document_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("annotation_task.id"))
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document.id"))
    annotator: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class AnnotationLabel(Base):
    """Append-only. Metrics use the latest SUBMITTED label per (task, doc, annotator, field,
    line_key); ``seq`` gives a total order independent of clock resolution."""

    __tablename__ = "annotation_label"
    __table_args__ = (
        CheckConstraint(_in("role", ANNOTATION_LABEL_ROLES), name="role"),
        CheckConstraint(_in("flag", ANNOTATION_FLAGS), name="flag"),
        CheckConstraint(_in("mode", ANNOTATION_MODES), name="mode"),
        CheckConstraint(
            "role <> 'adjudicator' OR (rationale IS NOT NULL AND btrim(rationale) <> '')",
            name="adjudicator_rationale",
        ),
        CheckConstraint(
            "flag <> 'value' OR (raw_value IS NOT NULL AND canonical_value IS NOT NULL)",
            name="value_present",
        ),
        CheckConstraint("evidence_page_no IS NULL OR evidence_page_no >= 1", name="evidence_page"),
        Index("ix_annotation_label_task_id_document_id", "task_id", "document_id"),
        Index("ix_annotation_label_document_id", "document_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=False), unique=True)
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("annotation_task.id"))
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document.id"))
    annotator: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    field_name: Mapped[str] = mapped_column(Text)
    line_key: Mapped[str] = mapped_column(Text, default="", server_default="")
    flag: Mapped[str] = mapped_column(Text)
    raw_value: Mapped[str | None] = mapped_column(Text)
    canonical_value: Mapped[str | None] = mapped_column(Text)
    evidence_page_no: Mapped[int | None] = mapped_column(Integer)
    evidence_bbox: Mapped[list[float] | None] = mapped_column(ARRAY(Float))
    evidence_text: Mapped[str | None] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(Text)
    guideline_version: Mapped[str] = mapped_column(Text)
    normalization_version: Mapped[str] = mapped_column(String(32))
    rationale: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)  # optional annotator note (migration 0017)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("annotation_label.id"))
    submitted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = _now()


class AnnotationScoreRun(Base):
    """Append-only metrics snapshot with the versions it was computed under."""

    __tablename__ = "annotation_score_run"
    __table_args__ = (
        CheckConstraint(_in("mode", ANNOTATION_MODES), name="mode"),
        Index("ix_annotation_score_run_task_id_created_at", "task_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = _pk()
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("annotation_task.id"))
    mode: Mapped[str] = mapped_column(Text)
    method_filter: Mapped[str | None] = mapped_column(Text)
    run_ids: Mapped[dict[str, Any]] = mapped_column(JSONB)  # {document_id: extraction_run_id}
    normalization_version: Mapped[str] = mapped_column(String(32))
    normalization_sha256: Mapped[str] = mapped_column(String(64))
    matching_version: Mapped[str] = mapped_column(String(32))
    gold_complete: Mapped[bool] = mapped_column(Boolean)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _now()
