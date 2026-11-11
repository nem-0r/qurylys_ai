"""Score resolved product gold against the latest extraction run of each document."""

from __future__ import annotations

import json
import uuid
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from qurylys.annotation import dto
from qurylys.annotation.forms import latest_run
from qurylys.annotation.metrics import (
    DISPUTED,
    EXCLUDED,
    GOLD,
    PENDING,
    BoqScore,
    Counts,
    GoldBoqLine,
    GoldUnit,
    new_boq_score,
    score_boq_page,
)
from qurylys.annotation.predicted import extracted_canonical
from qurylys.annotation.schemas import BOQ_V1, ROW_KIND, parse_line_key
from qurylys.annotation.service import DocState, TaskState, get_task, load_state
from qurylys.db.annotation_models import AnnotationScoreRun, AnnotationTask
from qurylys.db.models import BoqLine, DocumentPage, ExtractedField, ExtractionRun
from qurylys.evaluation import resolution as res
from qurylys.evaluation.boq_matching import MATCHING_VERSION
from qurylys.evaluation.models import BOQ_ALL_FIELDS, CONTRACT_FIELDS
from qurylys.evaluation.normalize import NORMALIZATION_VERSION, normalization_sha256, normalize


def gold_unit(r: res.Resolution) -> GoldUnit:
    if r.status in res.RESOLVED_STATUSES:
        return GoldUnit(GOLD, r.canonical)
    if r.status == res.EXCLUDED:
        return GoldUnit(EXCLUDED)
    if r.status == res.DISPUTED:
        return GoldUnit(DISPUTED)
    return GoldUnit(PENDING)


@dataclass
class _Group:
    docs: int = 0
    fields: dict[str, Counts] = field(default_factory=dict)
    boq: BoqScore | None = None


@dataclass
class ScoreComputation:
    result: dto.ScoreResult
    run_ids: dict[str, Any]
    errors: list[dict[str, Any]]


def _group_key(run: ExtractionRun) -> str:
    return "+".join(sorted(set(run.methods))) or "unknown"


def _score_contract(
    db: Session,
    ds: DocState,
    run: ExtractionRun,
    counts: dict[str, Counts],
    errors: list[dict[str, Any]],
) -> None:
    rows = {
        f.field_name: f
        for f in db.scalars(
            select(ExtractedField).where(ExtractedField.extraction_run_id == run.id)
        )
    }
    for name in CONTRACT_FIELDS:
        info = ds.units.get((name, ""))
        unit = gold_unit(info.resolution) if info else GoldUnit(PENDING)
        row = rows.get(name)
        pred = extracted_canonical(name, row.normalized_value, row.raw_value) if row else None
        outcome = counts.setdefault(name, Counts()).add(unit, pred)
        if outcome is not None:
            errors.append(
                {
                    "document_id": str(ds.document.id),
                    "field_name": name,
                    "line_key": "",
                    "gold": unit.canonical,
                    "pred": pred,
                    "outcome": outcome,
                }
            )


def _gold_lines_by_page(ds: DocState) -> dict[int, list[GoldBoqLine]]:
    per_line: dict[str, dict[str, GoldUnit]] = defaultdict(dict)
    for (fname, lk), info in ds.units.items():
        if lk:
            per_line[lk][fname] = gold_unit(info.resolution)
    pages: dict[int, list[tuple[int, GoldBoqLine]]] = defaultdict(list)
    for lk, values in per_line.items():
        parsed = parse_line_key(lk)
        if parsed is None:
            continue
        kind = values.get(ROW_KIND)
        if kind is not None and kind.kind == GOLD and kind.canonical != "item":
            continue  # section / subtotal / total rows are not scored lines
        pages[parsed[0]].append((parsed[1], GoldBoqLine(lk, values)))
    return {p: [g for _, g in sorted(items, key=lambda x: x[0])] for p, items in pages.items()}


def _pred_lines_by_page(
    db: Session, run: ExtractionRun, pages: list[int]
) -> dict[int, list[dict[str, str | None]]]:
    out: dict[int, list[dict[str, str | None]]] = defaultdict(list)
    rows = db.execute(
        select(BoqLine, DocumentPage.page_no)
        .join(DocumentPage, DocumentPage.id == BoqLine.document_page_id)
        .where(
            BoqLine.extraction_run_id == run.id,
            BoqLine.row_kind == "item",
            DocumentPage.page_no.in_(pages),
        )
        .order_by(DocumentPage.page_no, BoqLine.row_index)
    ).all()
    for ln, page_no in rows:
        out[page_no].append(
            {
                "item_code_raw": ln.item_code,
                "item_code": normalize("item_code", ln.item_code),
                "description": normalize("description", ln.description),
                "unit": normalize("unit", ln.unit_raw or ln.unit_normalized),
                "quantity": normalize("quantity", ln.quantity),
                "unit_price": normalize("unit_price", ln.unit_price),
                "line_total": normalize("line_total", ln.line_total),
            }
        )
    return out


def _score_boq(
    db: Session, ds: DocState, run: ExtractionRun, score: BoqScore, errors: list[dict[str, Any]]
) -> None:
    pages = ds.task_document.sampled_pages or []
    gold = _gold_lines_by_page(ds)
    pred = _pred_lines_by_page(db, run, pages)
    before = len(score.outcomes or [])
    for page in pages:
        score_boq_page(score, gold.get(page, []), pred.get(page, []))
    for o in (score.outcomes or [])[before:]:
        errors.append(
            {
                "document_id": str(ds.document.id),
                "field_name": o.field_name,
                "line_key": o.line_key,
                "gold": o.gold,
                "pred": o.pred,
                "outcome": o.outcome,
            }
        )


def compute(db: Session, state: TaskState, method_filter: str | None) -> ScoreComputation:
    task = state.task
    is_boq = task.schema == BOQ_V1
    groups: dict[str, _Group] = {}
    run_ids: dict[str, Any] = {}
    errors: list[dict[str, Any]] = []
    without = filtered = 0
    for did, ds in state.docs.items():
        run = latest_run(db, did)
        if run is None:
            without += 1
            continue
        key = _group_key(run)
        if method_filter is not None and key != method_filter:
            filtered += 1
            continue
        run_ids[str(did)] = {
            "extraction_run_id": str(run.id),
            "pipeline_version": run.pipeline_version,
            "methods": list(run.methods),
        }
        g = groups.setdefault(key, _Group())
        g.docs += 1
        if is_boq:
            g.boq = g.boq or new_boq_score()
            _score_boq(db, ds, run, g.boq, errors)
        else:
            _score_contract(db, ds, run, g.fields, errors)
    out_groups: dict[str, dto.GroupMetrics] = {}
    for key, g in sorted(groups.items()):
        if g.boq is not None:
            out_groups[key] = dto.GroupMetrics(
                docs=g.docs,
                fields={f: dto.FieldMetrics(**c.summary()) for f, c in g.boq.per_field.items()},
                lines=dto.LineMetrics(**g.boq.line_summary()),
            )
        else:
            out_groups[key] = dto.GroupMetrics(
                docs=g.docs,
                fields={
                    f: dto.FieldMetrics(**g.fields[f].summary())
                    for f in CONTRACT_FIELDS
                    if f in g.fields
                },
            )
    assisted = task.mode == "assisted"
    warnings: list[str] = []
    if assisted:
        warnings.append("assisted_labels_biased")
    if not state.gold_complete:
        warnings.append("gold_incomplete")
    if without:
        warnings.append("documents_without_extraction")
    if not out_groups:
        warnings.append("nothing_scored")
    result = dto.ScoreResult(
        schema_=task.schema,
        mode=task.mode,
        assisted_biased=assisted,
        gold_complete=state.gold_complete,
        docs_total=len(state.docs),
        docs_scored=sum(g.docs for g in groups.values()),
        docs_without_extraction=without,
        docs_filtered_out=filtered,
        groups=out_groups,
        warnings=warnings,
    )
    return ScoreComputation(result, run_ids, errors)


def score_task(db: Session, task: AnnotationTask, method_filter: str | None) -> AnnotationScoreRun:
    state = load_state(db, task)
    comp = compute(db, state, method_filter)
    row = AnnotationScoreRun(
        task_id=task.id,
        mode=task.mode,
        method_filter=method_filter,
        run_ids=comp.run_ids,
        normalization_version=NORMALIZATION_VERSION,
        normalization_sha256=normalization_sha256(),
        matching_version=MATCHING_VERSION,
        gold_complete=state.gold_complete,
        result=comp.result.model_dump(mode="json", by_alias=True),
    )
    db.add(row)
    db.commit()
    return row


def score_run_out(row: AnnotationScoreRun) -> dto.ScoreRunOut:
    return dto.ScoreRunOut(
        id=row.id,
        task_id=row.task_id,
        mode=row.mode,
        method_filter=row.method_filter,
        run_ids=row.run_ids,
        normalization_version=row.normalization_version,
        normalization_sha256=row.normalization_sha256,
        matching_version=row.matching_version,
        gold_complete=row.gold_complete,
        result=dto.ScoreResult.model_validate(row.result),
        created_at=row.created_at,
    )


def list_scores(db: Session, task_id: uuid.UUID) -> list[dto.ScoreRunOut]:
    rows = db.scalars(
        select(AnnotationScoreRun)
        .where(AnnotationScoreRun.task_id == task_id)
        .order_by(AnnotationScoreRun.created_at.desc(), AnnotationScoreRun.id.desc())
    )
    return [score_run_out(r) for r in rows]


def export_lines(db: Session, task_id: uuid.UUID) -> Iterator[str]:
    """JSONL: a meta line, one line per resolved gold unit, one per scored non-TP/TN error.
    Local analysis only (contains labelled document values): never commit the output."""
    task = get_task(db, task_id)
    state = load_state(db, task)
    comp = compute(db, state, None)

    def dump(obj: dict[str, Any]) -> str:
        return json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n"

    yield dump(
        {
            "type": "meta",
            "task_id": str(task.id),
            "schema": task.schema,
            "mode": task.mode,
            "guideline_version": task.guideline_version,
            "normalization_version": NORMALIZATION_VERSION,
            "normalization_sha256": normalization_sha256(),
            "matching_version": MATCHING_VERSION,
            "gold_complete": state.gold_complete,
            "assisted_biased": task.mode == "assisted",
            "scored_fields": list(CONTRACT_FIELDS if task.schema != BOQ_V1 else BOQ_ALL_FIELDS),
        }
    )
    for did, ds in state.docs.items():
        for (fname, lk), info in sorted(ds.units.items()):
            yield dump(
                {
                    "type": "gold",
                    "document_id": str(did),
                    "field_name": fname,
                    "line_key": lk,
                    "status": info.resolution.status,
                    "flag": info.resolution.flag,
                    "canonical": info.resolution.canonical,
                    "comments": [
                        {"role": lab.role, "annotator": lab.annotator, "comment": lab.comment}
                        for lab in (info.a, info.b, info.adjudication)
                        if lab is not None and lab.comment
                    ],
                }
            )
    for err in comp.errors:
        if err["outcome"] not in ("tp", "tn"):
            yield dump({"type": "error", **err})
