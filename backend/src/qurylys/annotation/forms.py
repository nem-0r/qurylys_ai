"""Annotator form payload. BLIND GUARANTEE: in blind mode this module never reads extraction
tables at all - ``system_values`` is only called for assisted tasks, and the payload is built
from the task schema, the document's own metadata and this annotator's own labels."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from qurylys.annotation import dto, service
from qurylys.annotation.schemas import BOQ_ROW_KINDS, BOQ_V1, fields_for
from qurylys.db.annotation_models import AnnotationTask
from qurylys.db.models import BoqLine, DocumentPage, ExtractedField, ExtractionRun
from qurylys.db.published_runs import published_run_query


def latest_run(db: Session, document_id: uuid.UUID) -> ExtractionRun | None:
    """Current published prediction for assisted forms and new score snapshots."""
    return db.scalars(
        select(ExtractionRun).where(
            ExtractionRun.id == published_run_query(document_id).scalar_subquery(),
            ExtractionRun.document_id == document_id,
            ExtractionRun.status != "failed",
        )
    ).first()


def system_values(
    db: Session, task: AnnotationTask, document_id: uuid.UUID, sampled_pages: list[int] | None
) -> dto.SystemValues:
    run = latest_run(db, document_id)
    if run is None:
        return dto.SystemValues(extraction_run_id=None, fields=[], boq_lines=[])
    fields: list[dto.SystemField] = []
    lines: list[dto.SystemBoqLine] = []
    if task.schema != BOQ_V1:
        for f in db.scalars(
            select(ExtractedField)
            .where(ExtractedField.extraction_run_id == run.id)
            .order_by(ExtractedField.field_name)
        ):
            fields.append(
                dto.SystemField(
                    field_name=f.field_name,
                    raw_value=f.raw_value,
                    normalized_value=f.normalized_value,
                    confidence=(
                        float(f.uncalibrated_confidence)
                        if f.uncalibrated_confidence is not None
                        else None
                    ),
                    method=f.method,
                )
            )
    else:
        rows = db.execute(
            select(BoqLine, DocumentPage.page_no)
            .join(DocumentPage, DocumentPage.id == BoqLine.document_page_id)
            .where(
                BoqLine.extraction_run_id == run.id,
                DocumentPage.page_no.in_(sampled_pages or []),
            )
            .order_by(DocumentPage.page_no, BoqLine.row_index)
        ).all()
        for ln, page_no in rows:
            lines.append(
                dto.SystemBoqLine(
                    page_no=page_no,
                    row_index=ln.row_index,
                    row_kind=ln.row_kind,
                    item_code=ln.item_code,
                    description=ln.description,
                    unit=ln.unit_raw,
                    quantity=ln.quantity_raw,
                    unit_price=ln.unit_price_raw,
                    line_total=ln.line_total_raw,
                    row_bbox=[float(x) for x in ln.row_bbox],
                )
            )
    return dto.SystemValues(extraction_run_id=run.id, fields=fields, boq_lines=lines)


def build_form(
    db: Session,
    task: AnnotationTask,
    document_id: uuid.UUID,
    annotator: str,
    role: str,
) -> dto.FormOut:
    td, document = service.get_task_document(db, task, document_id)
    service.require_assignment(db, task, document_id, annotator, role)
    heads = service.annotator_heads(db, task.id, document_id, annotator, role)
    ordered = sorted(heads.values(), key=lambda h: (h.field_name, h.line_key))
    return dto.FormOut(
        task_id=task.id,
        document_id=document_id,
        schema_=task.schema,
        mode=task.mode,
        guideline_version=task.guideline_version,
        pages=document.page_count or document.processed_page_count,
        sampled_pages=td.sampled_pages,
        fields=[
            dto.FormField(name=f.name, value_type=f.value_type, scored=f.scored)
            for f in fields_for(task.schema)
        ],
        row_kinds=list(BOQ_ROW_KINDS) if task.schema == BOQ_V1 else None,
        labels=[service.label_out(h) for h in ordered],
        submitted=bool(heads) and all(h.submitted for h in heads.values()),
        system=system_values(db, task, document_id, td.sampled_pages)
        if task.mode == "assisted"
        else None,
    )
