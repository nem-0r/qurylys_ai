"""Immutable package snapshots with append-only manual decisions."""

import copy
import hashlib
import time
import uuid
from collections import Counter
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from qurylys.core.config import get_settings
from qurylys.core.errors import ApiProblem
from qurylys.db.ids import new_id
from qurylys.db.models import Document, Project
from qurylys.db.package_models import PackageDecision, PackageRun, PackageTemplate
from qurylys.db.project_inputs import lock_project_inputs
from qurylys.jobs.isolation import run_isolated
from qurylys.packages.classifier import VERSION, classify
from qurylys.packages.presence import PresenceReport, inspect_presence
from qurylys.packages.schemas import DecisionInput, TemplateInput
from qurylys.storage import Storage

MAX_DOCUMENTS = 50
MAX_TOTAL_BYTES = 200 * 1024 * 1024


def project(db: Session, project_id: uuid.UUID) -> None:
    if db.get(Project, project_id) is None:
        raise ApiProblem(404, "not-found", "Project not found")


def template(db: Session, project_id: uuid.UUID, template_id: uuid.UUID) -> PackageTemplate:
    row = db.get(PackageTemplate, template_id)
    if row is None or row.project_id != project_id:
        raise ApiProblem(404, "not-found", "Checklist not found")
    return row


def template_out(row: PackageTemplate) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "project_id": str(row.project_id),
        "name": row.name,
        "version": row.version,
        "parent_id": str(row.parent_id) if row.parent_id else None,
        "source": row.source,
        "items": row.items,
        "created_at": row.created_at.isoformat(),
        "user_defined": True,
    }


def create_template(
    db: Session, project_id: uuid.UUID, body: TemplateInput, parent: uuid.UUID | None = None
) -> PackageTemplate:
    project(db, project_id)
    lock_project_inputs(db, project_id)
    previous = template(db, project_id, parent) if parent else None
    name = previous.name if previous else body.name
    latest = db.scalar(
        select(func.max(PackageTemplate.version)).where(
            PackageTemplate.project_id == project_id, PackageTemplate.name == name
        )
    )
    if (previous is None and latest is not None) or (
        previous is not None and latest != previous.version
    ):
        raise ApiProblem(409, "package-conflict", "Checklist version changed")
    if previous and body.name != previous.name:
        raise ApiProblem(422, "validation-error", "Version must retain the checklist name")
    row = PackageTemplate(
        id=new_id(),
        project_id=project_id,
        name=name,
        version=(latest or 0) + 1,
        parent_id=parent,
        source=body.source,
        items=[item.model_dump() for item in body.items],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _documents(db: Session, project_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(Document)
        .where(Document.project_id == project_id)
        .order_by(Document.id)
        .limit(MAX_DOCUMENTS + 1)
    ).all()
    if len(rows) > MAX_DOCUMENTS or sum(row.size_bytes for row in rows) > MAX_TOTAL_BYTES:
        raise ApiProblem(413, "package-limit", "Package inspection limit exceeded")
    return [
        {
            "document_id": str(row.id),
            "filename": row.filename_original,
            "sha256": row.sha256,
            "size_bytes": row.size_bytes,
            "declared_type": row.doc_type,
            "storage_key": row.storage_key,
        }
        for row in rows
    ]


def _manifest(documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in row.items() if k != "storage_key"} for row in documents]


def skipped_document(row: dict[str, Any]) -> dict[str, Any]:
    base = {k: v for k, v in row.items() if k != "storage_key"}
    return {
        **base,
        "row_id": str(new_id()),
        "classification": "unknown",
        "status": "not_checked",
        "reason": "deadline_exceeded",
        "evidence": [],
    }


def presence_summary(report: PresenceReport) -> dict[str, Any]:
    """Experimental output: only `unknown|candidates` per kind, never authenticity or absence.

    A candidate is a region a human should look at. `unknown` means "nothing proposed", which
    is NOT evidence that a seal/signature is missing (or present).
    """
    found: dict[str, list[dict[str, Any]]] = {"seal_like": [], "signature_like": []}
    for page in report.pages:
        for candidate in page.candidates:
            found[candidate.kind].append(
                {"page_no": page.page_no, "bbox": list(candidate.bbox), "kind": candidate.kind}
            )
    return {
        "experimental": True,
        "method_version": report.method_version,
        "status": report.status,
        "reason": report.reason,
        "seal": "candidates" if found["seal_like"] else "unknown",
        "signature": "candidates" if found["signature_like"] else "unknown",
        "candidates": found["seal_like"] + found["signature_like"],
        "checked_pages": report.checked_pages,
        "note": "Candidate regions for human review; not authenticity, validity or absence.",
    }


def inspect_document(row: dict[str, Any], storage: Storage) -> dict[str, Any]:
    base = {k: v for k, v in row.items() if k != "storage_key"}
    base.update(
        row_id=str(new_id()),
        classification="unknown",
        status="not_checked",
        reason="original_unavailable",
        evidence=[],
    )
    try:
        digest, size = hashlib.sha256(), 0
        with storage.open("originals", row["storage_key"]) as stream:
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > row["size_bytes"]:
                    break
                digest.update(chunk)
        if size != row["size_bytes"] or digest.hexdigest() != row["sha256"]:
            return {**base, "reason": "original_mismatch"}
    except Exception:
        return base
    extra: dict[str, Any] = {}
    if get_settings().package_presence_enabled:  # experimental, default OFF
        try:
            extra["presence"] = presence_summary(
                inspect_presence(
                    storage.local_path("originals", row["storage_key"]),
                    expected_sha256=row["sha256"],
                    size_bytes=row["size_bytes"],
                )
            )
        except Exception:
            extra["presence"] = {"experimental": True, "status": "not_checked", "reason": "error"}
    try:
        blocks = run_isolated(
            "package_text",
            storage.local_path("originals", row["storage_key"]),
            memory_mb=512,
            cpu_s=5,
            wall_timeout_s=8,
        )
        return {**base, **extra, **classify(blocks, row["declared_type"])}
    except Exception:
        return {**base, **extra, "reason": "text_unavailable"}


def requirements(
    items: list[dict[str, Any]], documents: list[dict[str, Any]], ids: list[str] | None = None
) -> list[dict[str, Any]]:
    counts = Counter(
        row["classification"]
        for row in documents
        if row["status"] == "classified" and row.get("decision_action") != "dismiss"
    )
    return [
        {
            **item,
            "row_id": ids[index] if ids else str(new_id()),
            "found_count": counts[item["kind"]],
            "status": "present" if counts[item["kind"]] >= item["min_count"] else "missing",
        }
        for index, item in enumerate(items)
    ]


def create_run(
    db: Session, project_id: uuid.UUID, template_id: uuid.UUID | None, storage: Storage
) -> PackageRun:
    project(db, project_id)
    checklist = template_out(template(db, project_id, template_id)) if template_id else None
    docs = _documents(db, project_id)
    manifest = _manifest(docs)
    # Native work holds no transaction/project locks. Everything below uses plain copies.
    db.rollback()
    settings = get_settings()
    deadline = time.monotonic() + settings.package_inspection_deadline_s
    inspected: list[dict[str, Any]] = []
    skipped = 0
    for doc in docs:
        if time.monotonic() >= deadline:  # total budget spent: report the rest honestly
            skipped += 1
            inspected.append(skipped_document(doc))
            continue
        inspected.append(inspect_document(doc, storage))
    failed = sum(row["status"] == "not_checked" for row in inspected)
    status = (
        "failed" if inspected and failed == len(inspected) else "partial" if failed else "completed"
    )
    report = {
        "scope": "user_defined_inventory",
        "page_scope": "first_page_only",
        "template": checklist,
        "input_manifest": manifest,
        "documents": inspected,
        "requirements": requirements(checklist["items"], inspected) if checklist else [],
        "classification_only": checklist is None,
        "inspection": {
            "deadline_s": settings.package_inspection_deadline_s,
            "deadline_exceeded": skipped > 0,
            "documents_skipped": skipped,
            "presence_enabled": settings.package_presence_enabled,
        },
    }
    lock_project_inputs(db, project_id)
    if _manifest(_documents(db, project_id)) != manifest:
        db.rollback()
        raise ApiProblem(409, "package-conflict", "Package inputs changed; run again")
    row = PackageRun(
        id=new_id(),
        project_id=project_id,
        template_id=template_id,
        status=status,
        classifier_version=VERSION,
        report=report,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def run(db: Session, project_id: uuid.UUID, run_id: uuid.UUID) -> PackageRun:
    row = db.get(PackageRun, run_id)
    if row is None or row.project_id != project_id:
        raise ApiProblem(404, "not-found", "Package report not found")
    return row


def view(db: Session, row: PackageRun) -> dict[str, Any]:
    report = copy.deepcopy(row.report)
    histories: dict[str, list[dict[str, Any]]] = {}
    for decision in db.scalars(
        select(PackageDecision)
        .where(PackageDecision.run_id == row.id)
        .order_by(PackageDecision.seq)
    ):
        histories.setdefault(str(decision.row_id), []).append(
            {
                "seq": decision.seq,
                "action": decision.action,
                "classification": decision.classification,
                "actor": decision.actor,
                "comment": decision.comment,
                "created_at": decision.created_at.isoformat(),
            }
        )
    for document in report["documents"]:
        history = histories.get(document["row_id"], [])
        for item in history:
            if item["action"] == "reclassify":
                document["classification"] = item["classification"]
                document["status"] = (
                    "unclassified" if item["classification"] == "unknown" else "classified"
                )
        document.update(
            history=history,
            review_seq=history[-1]["seq"] if history else 0,
            decision_action=history[-1]["action"] if history else None,
        )
    current = (
        requirements(
            report["template"]["items"],
            report["documents"],
            [r["row_id"] for r in report["requirements"]],
        )
        if report["template"]
        else []
    )
    for item in current:
        history = histories.get(item["row_id"], [])
        item.update(
            history=history,
            review_seq=history[-1]["seq"] if history else 0,
            decision_action=history[-1]["action"] if history else None,
        )
    report["requirements"] = current
    return {
        "id": str(row.id),
        "project_id": str(row.project_id),
        "status": row.status,
        "classifier_version": row.classifier_version,
        "created_at": row.created_at.isoformat(),
        "snapshot": row.report,
        "current": report,
    }


def decide(
    db: Session, project_id: uuid.UUID, run_id: uuid.UUID, row_id: uuid.UUID, body: DecisionInput
) -> dict[str, Any]:
    project(db, project_id)
    lock_project_inputs(db, project_id)
    report = run(db, project_id, run_id)
    target = next(
        (
            r
            for r in report.report["documents"] + report.report["requirements"]
            if r["row_id"] == str(row_id)
        ),
        None,
    )
    if target is None:
        raise ApiProblem(404, "not-found", "Report row not found")
    seq = (
        db.scalar(
            select(func.max(PackageDecision.seq)).where(
                PackageDecision.run_id == run_id, PackageDecision.row_id == row_id
            )
        )
        or 0
    )
    if body.expected_seq != seq:
        raise ApiProblem(409, "package-conflict", "Package decision changed")
    if body.action == "reclassify" and (
        "document_id" not in target or target["status"] == "not_checked"
    ):
        raise ApiProblem(422, "validation-error", "This report row cannot be reclassified")
    db.add(
        PackageDecision(
            id=new_id(),
            run_id=run_id,
            row_id=row_id,
            seq=seq + 1,
            action=body.action,
            classification=body.classification,
            actor=body.actor,
            comment=body.comment,
        )
    )
    db.commit()
    return view(db, report)
