"""Data access of the review graph behind a small protocol.

The graph never touches the database directly: ``SqlReviewBackend`` delegates to the existing
validation service (rules, runs, PATCH semantics) and the existing field-review service, so the
graph adds orchestration only, no second implementation of any business rule. Unit tests use an
in-memory fake of the same protocol.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Callable, Iterable
from typing import Any, Protocol

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from qurylys.core.errors import ApiProblem
from qurylys.db.models import (
    ExtractedField,
    ExtractionRun,
    FieldReview,
    FindingEvent,
    FindingField,
    ValidationFinding,
)
from qurylys.documents import review as review_service
from qurylys.validation import service

REASON_CODE = "wrong_value"  # field_review.reason_code used for graph-applied corrections


class ReviewBackend(Protocol):
    def load_project_data(self, project_id: str) -> dict[str, Any]: ...

    def run_checks(self, project_id: str) -> dict[str, Any]:
        """Deterministic validation. -> {run_id, status, error, counts}."""

    def review_queue(self, project_id: str, severities: frozenset[str]) -> list[dict[str, Any]]:
        """Open findings of the latest run that need a human, most severe first."""

    def snapshot(self, project_id: str) -> dict[str, Any]:
        """{run_id, total, by_status, by_category, remaining_open: [brief...]} of the latest run."""

    def apply_decision(
        self, project_id: str, finding: dict[str, Any], decision: dict[str, Any]
    ) -> dict[str, Any]:
        """-> {outcome: 'applied'|'rejected', problem: {status, slug, detail}|None}."""


def _problem(exc: ApiProblem) -> dict[str, Any]:
    return {"status": exc.status, "slug": exc.slug, "detail": exc.detail or exc.title}


def finding_view(
    f: ValidationFinding, field_ids: list[str], field_seqs: dict[str, int] | None = None
) -> dict[str, Any]:
    return {
        "id": str(f.id),
        "subject_key": f.subject_key,
        "rule_id": f.rule_id,
        "category": f.category,
        "severity": f.severity,
        "explanation": f.explanation,
        "expected": None if f.expected is None else str(f.expected),
        "actual": None if f.actual is None else str(f.actual),
        "details": f.details,
        "evidence": list(f.evidence),
        "affected_fields": list(f.affected_fields),
        "affected_lines": list(f.affected_lines),
        "field_ids": field_ids,
        # latest field_review.seq the reviewer sees per field (0 = never reviewed); a correction
        # must echo it back as expected_field_seq so a stale view cannot overwrite another review
        "field_seqs": field_seqs or {},
        "document_id": None if f.document_id is None else str(f.document_id),
        "status": f.status,
        "version": f.version,
    }


class SqlReviewBackend:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._sf = session_factory

    def load_project_data(self, project_id: str) -> dict[str, Any]:
        with self._sf() as s:
            boqs, contracts = service.load_inputs(s, uuid.UUID(project_id))
        return {
            "boq_documents": len(boqs),
            "contract_documents": len(contracts),
            "boq_lines": sum(len(b.lines) for b in boqs),
            "contract_fields": sum(len(c.field_ids) for c in contracts),
        }

    def run_checks(self, project_id: str) -> dict[str, Any]:
        with self._sf() as s:
            run = service.run_validation(s, uuid.UUID(project_id))
            return {
                "run_id": str(run.id),
                "status": run.status,
                "error": run.error,
                "counts": run.counts,
            }

    def _latest_findings(self, s: Session, project_id: str) -> tuple[Any, list[ValidationFinding]]:
        run = service.latest_run(s, uuid.UUID(project_id))
        if run is None:
            return None, []
        rows = list(
            s.scalars(
                select(ValidationFinding)
                .where(ValidationFinding.validation_run_id == run.id)
                .order_by(ValidationFinding.created_at, ValidationFinding.id)
            )
        )
        return run, rows

    def _field_ids(self, s: Session, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
        out: dict[uuid.UUID, list[str]] = {}
        for fid, xid in s.execute(
            select(FindingField.finding_id, FindingField.extracted_field_id).where(
                FindingField.finding_id.in_(list(ids))
            )
        ):
            out.setdefault(fid, []).append(str(xid))
        return out

    def review_queue(self, project_id: str, severities: frozenset[str]) -> list[dict[str, Any]]:
        with self._sf() as s:
            run = service.latest_run(s, uuid.UUID(project_id))
            if run is None:
                return []
            rank = case(
                (ValidationFinding.severity == "error", 0),
                (ValidationFinding.severity == "warning", 1),
                else_=2,
            )
            rows = list(
                s.scalars(
                    select(ValidationFinding)
                    .where(
                        ValidationFinding.validation_run_id == run.id,
                        ValidationFinding.status == "open",
                        ValidationFinding.severity.in_(sorted(severities)),
                    )
                    .order_by(rank, ValidationFinding.created_at, ValidationFinding.id)
                )
            )
            fields = self._field_ids(s, [f.id for f in rows])
            seqs = self._field_seqs(s, {x for ids in fields.values() for x in ids})
            return [
                finding_view(
                    f, fields.get(f.id, []), {x: seqs.get(x, 0) for x in fields.get(f.id, [])}
                )
                for f in rows
            ]

    def _field_seqs(self, s: Session, field_ids: set[str]) -> dict[str, int]:
        if not field_ids:
            return {}
        # Reviews belong to (document, field name), not a particular extraction run.
        # One grouped query also sees reviews made against earlier runs after reprocessing.
        rows = s.execute(
            select(ExtractedField.id, func.coalesce(func.max(FieldReview.seq), 0))
            .join(ExtractionRun, ExtractionRun.id == ExtractedField.extraction_run_id)
            .outerjoin(
                FieldReview,
                and_(
                    FieldReview.document_id == ExtractionRun.document_id,
                    FieldReview.field_name == ExtractedField.field_name,
                ),
            )
            .where(ExtractedField.id.in_([uuid.UUID(xid) for xid in field_ids]))
            .group_by(ExtractedField.id)
        )
        return {str(xid): seq for xid, seq in rows}

    def snapshot(self, project_id: str) -> dict[str, Any]:
        with self._sf() as s:
            run, rows = self._latest_findings(s, project_id)
            return {
                "run_id": None if run is None else str(run.id),
                "total": len(rows),
                "by_status": dict(Counter(f.status for f in rows)),
                "by_category": dict(Counter(f.category for f in rows)),
                "remaining_open": [
                    {
                        "id": str(f.id),
                        "subject_key": f.subject_key,
                        "rule_id": f.rule_id,
                        "category": f.category,
                        "severity": f.severity,
                    }
                    for f in rows
                    if f.status == "open"
                ],
            }

    def apply_decision(
        self, project_id: str, finding: dict[str, Any], decision: dict[str, Any]
    ) -> dict[str, Any]:
        try:
            with self._sf() as s:
                self._apply(s, finding, decision)
        except ApiProblem as exc:
            if exc.status == 409 and self._already_applied(finding, decision):
                # Replay after a crash between the business commit and the checkpoint write
                # (B3 #20): the decision is already in the audit trail; do not re-apply or
                # report it as rejected.
                return {"outcome": "applied", "problem": None}
            return {"outcome": "rejected", "problem": _problem(exc)}
        return {"outcome": "applied", "problem": None}

    def _already_applied(self, finding: dict[str, Any], d: dict[str, Any]) -> bool:
        """True iff the finding's current state/audit trail is exactly the result of this
        decision (same reviewer, comment and target), i.e. a committed earlier attempt."""
        try:
            fid = uuid.UUID(finding["id"])
            actor = str(d.get("reviewer") or "local")
            kind = d["decision"]
            expected_version = int(d["expected_version"])
            with self._sf() as s:
                row = s.get(ValidationFinding, fid)
                last = s.scalar(
                    select(FindingEvent)
                    .where(FindingEvent.finding_id == fid)
                    .order_by(FindingEvent.seq.desc())
                    .limit(1)
                )
                if row is None or last is None or last.actor != actor:
                    return False
                if kind in ("confirm", "dismiss"):
                    target = "confirmed" if kind == "confirm" else "dismissed"
                    return (
                        row.status == target
                        and row.version == expected_version + 1
                        and last.event_type == "status_changed"
                        and last.to_status == target
                        and last.comment == d.get("comment")
                    )
                # correct: a comment event written in the same transaction as the field review
                comment = d.get("comment")
                if last.event_type != "comment" or row.version != expected_version:
                    return False
                field_ids = finding.get("field_ids", [])
                wanted = d.get("field_id") or (field_ids[0] if len(field_ids) == 1 else None)
                if wanted not in field_ids:
                    return False
                field = s.get(ExtractedField, uuid.UUID(wanted)) if wanted else None
                if field is None or d.get("expected_field_seq") is None:
                    return False
                expected_comment = (
                    f"correction of {field.field_name} applied via review session"
                    + (f": {comment}" if comment else "")
                )
                raw = d.get("corrected_value")
                if last.comment != expected_comment or not isinstance(raw, str):
                    return False
                # add_review stores a canonical correction, while the checkpoint
                # retains the human's submitted decimal/date/currency spelling.
                corrected = review_service.normalize_correction(field.value_type, raw)
                run = s.get(ExtractionRun, field.extraction_run_id)
                latest = (
                    review_service.latest_review(s, run.document_id, field.field_name)
                    if run
                    else None
                )
                return bool(
                    latest is not None
                    and latest.action == "correct"
                    and latest.seq == int(d["expected_field_seq"]) + 1
                    and latest.reviewer == actor
                    and latest.extracted_field_id == field.id
                    and latest.reason_code == REASON_CODE
                    and latest.comment == comment
                    and latest.corrected_value == corrected
                )
        except Exception:
            return False

    def _apply(self, s: Session, finding: dict[str, Any], d: dict[str, Any]) -> None:
        fid = uuid.UUID(finding["id"])
        actor = str(d.get("reviewer") or "local")
        comment = d.get("comment")
        kind = d["decision"]
        if kind in ("confirm", "dismiss"):
            service.update_finding_status(
                s,
                fid,
                status="confirmed" if kind == "confirm" else "dismissed",
                comment=comment,
                expected_version=int(d["expected_version"]),
                actor=actor,
            )
            return
        # correct: append-only field review through the existing review service; the finding
        # is then closed by the revalidation node (resolved_by_correction) if the data now pass.
        # Same project validation lock as run_validation / PATCH: refresh the finding under it,
        # require its run to be the latest, then do checks + correction in ONE transaction.
        row = service.lock_and_refresh_finding(s, fid)
        if row.version != int(d["expected_version"]):
            raise ApiProblem(
                409, "finding-conflict", "Finding conflict",
                "The finding was changed since you loaded it", current_version=row.version,
            )  # fmt: skip
        if row.status != "open":
            raise ApiProblem(409, "not-pending", "Finding is not open", f"status={row.status}")
        candidates: list[str] = finding.get("field_ids", [])
        wanted = d.get("field_id")
        if wanted is not None:
            if wanted not in candidates:
                raise ApiProblem(
                    422, "validation-error", "Validation error",
                    "field_id is not linked to this finding",
                )  # fmt: skip
            field_id = wanted
        elif len(candidates) == 1:
            field_id = candidates[0]
        else:
            raise ApiProblem(
                422, "not-correctable", "Finding cannot be corrected here",
                "A correction needs exactly one linked extracted field (pass field_id)"
                if candidates
                else "This finding is not linked to an extracted field",
            )  # fmt: skip
        field = s.get(ExtractedField, uuid.UUID(field_id))
        if field is None:
            raise ApiProblem(404, "not-found", "Field not found")
        run = s.get(ExtractionRun, field.extraction_run_id)
        assert run is not None
        if d.get("expected_field_seq") is None:
            raise ApiProblem(
                422, "validation-error", "Validation error",
                "expected_field_seq is required for a correction",
            )  # fmt: skip
        review_service.add_review(
            s,
            field,
            run.document_id,
            action="correct",
            value=d.get("corrected_value"),
            reason_code=REASON_CODE,
            comment=comment,
            reviewer=actor,
            expected_seq=int(d["expected_field_seq"]),
            commit=False,
        )
        service.add_event(
            s, fid, service._next_seq(s, fid), "comment", row.status, row.status, actor,
            f"correction of {field.field_name} applied via review session"
            + (f": {comment}" if comment else ""),
        )  # fmt: skip
        s.commit()
