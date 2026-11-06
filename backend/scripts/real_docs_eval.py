"""Read-only, privacy-minimized metrics from the local public-document product test.

Run from the repository root with backend/.venv/bin/python backend/scripts/real_docs_eval.py.
The uploader owns API_STATE.json. This collector makes GET requests only, never calls a
model, never persists extracted values, and does not calculate accuracy without gold.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from typing import Any
from uuid import UUID

import httpx

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "var" / "real_docs"
BASE = "http://127.0.0.1:8001/api/v1"
FIELDS = (
    "contract_number",
    "contract_date",
    "customer",
    "contractor",
    "total_amount",
    "currency",
    "completion_deadline",
)
STAGES = {
    "inspect",
    "detect_language",
    "text",
    "ocr",
    "tables",
    "extract",
    "llm",
    "validate",
    "evidence",
    "persist",
}
JOB_STATUSES = {
    "PENDING",
    "QUEUED",
    "PROCESSING",
    "COMPLETED",
    "PARTIALLY_COMPLETED",
    "FAILED",
    "CANCELLED",
    "RETRYING",
}
RULES = {
    "boq.unparseable_number.v1",
    "boq.number_ambiguous.v1",
    "boq.missing_value.v1",
    "boq.line_arithmetic.v1",
    "boq.nonpositive.v1",
    "boq.unknown_unit.v1",
    "boq.duplicate_code.v1",
    "boq.sum_total.v1",
    "boq.total_missing.v1",
    "boq.sum_skipped.v1",
    "boq.subtotal.v1",
    "boq.vat_total.v1",
    "boq.vat_rate.v1",
    "boq.no_lines.v1",
    "llm.unlocated.v1",
    "contract.number_homoglyph.v1",
    "compare.contract_boq_total.v1",
    "compare.selection.v1",
}


def choice(value: Any, allowed: set[str] | tuple[str, ...]) -> str:
    return value if isinstance(value, str) and value in allowed else "unknown"


def count(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def uid(value: Any) -> str:
    return str(UUID(str(value)))


def elapsed(job: dict[str, Any]) -> float | None:
    """Queue-inclusive elapsed; stage durations are separately recorded, not conflated."""
    if not job.get("created_at") or not job.get("finished_at"):
        return None
    try:
        start = datetime.fromisoformat(job["created_at"].replace("Z", "+00:00"))
        finish = datetime.fromisoformat(job["finished_at"].replace("Z", "+00:00"))
        seconds = (finish - start).total_seconds()
        return round(seconds, 3) if seconds >= 0 else None
    except (ValueError, TypeError, AttributeError):
        return None


class Collector:
    def __init__(self, client: httpx.Client) -> None:
        self.client = client
        self.errors: list[dict[str, Any]] = []

    def get(self, path: str, label: str, params: dict[str, Any] | None = None) -> Any:
        # Absolute destination cannot be influenced by cursor, manifest or state values.
        try:
            response = self.client.get(BASE + path, params=params, follow_redirects=False)
        except httpx.HTTPError:
            self.errors.append({"endpoint": label, "failure": "transport"})
            return None
        if response.status_code != 200:
            self.errors.append({"endpoint": label, "http_status": response.status_code})
            return None
        try:
            return response.json()
        except ValueError:
            self.errors.append({"endpoint": label, "failure": "invalid_json"})
            return None

    def findings(self, project_id: str) -> dict[str, Any]:
        by_rule: Counter[str] = Counter()
        by_document: dict[str, Counter[str]] = {}
        project_level: Counter[str] = Counter()
        cursor: str | None = None
        seen: set[str] = set()
        run_id: str | None = None
        run_status = "not_run"
        complete = True
        total = 0
        for _ in range(1000):
            params: dict[str, Any] = {"limit": 200}
            if cursor:
                params["cursor"] = cursor
            if run_id:
                params["run_id"] = run_id
            body = self.get(f"/projects/{project_id}/findings", "findings", params)
            if not isinstance(body, dict):
                complete = False
                break
            run = body.get("run")
            if run:
                run_id = uid(run["id"])
                run_status = choice(
                    run.get("status"), {"completed", "failed", "running", "incomplete"}
                )
            for finding in body.get("items", []):
                rule = choice(finding.get("rule_id"), RULES)
                by_rule[rule] += 1
                total += 1
                if finding.get("document_id"):
                    did = uid(finding["document_id"])
                    by_document.setdefault(did, Counter())[rule] += 1
                else:
                    # Multi-document comparisons have no unique document owner.
                    project_level[rule] += 1
            cursor = body.get("next_cursor")
            if not cursor:
                break
            if cursor in seen:
                complete = False
                self.errors.append({"endpoint": "findings", "failure": "cursor_cycle"})
                break
            seen.add(cursor)
        else:
            complete = False
        return {
            "run_id": run_id,
            "status": run_status,
            "complete": complete,
            "total_observed": total,
            "by_rule": dict(by_rule),
            "by_document": {k: dict(v) for k, v in by_document.items()},
            "project_level_by_rule": dict(project_level),
        }

    def document(
        self, source: dict[str, Any], mapping: dict[str, Any], project_id: str
    ) -> dict[str, Any]:
        sid = str(source["id"])
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", sid):
            raise ValueError("invalid document identifier")
        row: dict[str, Any] = {
            "id": sid,
            "doc_type_guess": choice(source.get("doc_type_guess"), {"contract", "boq", "other"}),
            "language_guess": choice(source.get("language_guess"), {"ru", "kk", "mixed"}),
            "format": choice(source.get("format"), {"pdf", "docx", "xls", "xlsx", "zip", "image"}),
            "source_pages": count(source.get("pages")),
            "collection_status": "not_uploaded",
        }
        if not mapping.get("document_id"):
            return row
        did = uid(mapping["document_id"])
        row["document_id"] = did
        before = len(self.errors)
        doc = self.get(f"/documents/{did}", "document")
        if not isinstance(doc, dict):
            row["collection_status"] = "api_error"
            row["api_errors"] = self.errors[before:]
            return row
        if uid(doc["project_id"]) != project_id:
            raise ValueError("document is outside the selected project")
        row.update(
            {
                "collection_status": "collected",
                "language_detected": choice(doc.get("language"), {"ru", "kk", "mixed"}),
                "doc_type_detected": choice(
                    doc.get("doc_type"), {"contract", "boq", "other", "unknown"}
                ),
                "page_count": count(doc.get("page_count")),
                "index_status": choice(
                    doc.get("index_status"), {"not_indexed", "pending", "indexed", "failed"}
                ),
            }
        )
        jid = mapping.get("job_id") or (doc.get("latest_job") or {}).get("id")
        job = self.get(f"/jobs/{uid(jid)}", "job") if jid else None
        if isinstance(job, dict):
            if uid(job["document_id"]) != did:
                raise ValueError("job does not belong to document")
            row["job_status"] = choice(job.get("status"), JOB_STATUSES)
            row["attempts"] = count(job.get("attempts"))
            row["queue_inclusive_elapsed_s"] = elapsed(job)
            row["job_error_present"] = bool(job.get("error"))
            stages = []
            for stage in job.get("stages", []):
                stages.append(
                    {
                        "stage": choice(stage.get("stage"), STAGES),
                        "status": choice(stage.get("status"), {"succeeded", "failed", "skipped"}),
                        "duration_ms": count(stage.get("duration_ms")),
                    }
                )
            row["stages"] = stages
        else:
            row["job_status"] = "unavailable"
        pages = self.get(f"/documents/{did}/pages", "pages")
        if isinstance(pages, list):
            row["pages_observed"] = len(pages)
            row["scanned_pages"] = sum(p.get("is_probably_scanned") is True for p in pages)
            row["text_layer_pages"] = sum(p.get("has_text_layer") is True for p in pages)
        fields = self.get(f"/documents/{did}/fields", "fields")
        if isinstance(fields, dict):
            row["extraction_run_present"] = fields.get("extraction_run_id") is not None
            output: dict[str, Any] = {}
            for field in fields.get("fields", []):
                name = field.get("field_name")
                if name not in FIELDS:
                    continue
                value = field.get("current_value")
                found = value is not None and not (isinstance(value, str) and not value.strip())
                evidence = field.get("evidence") or []
                output[name] = {
                    "found": found,
                    "evidence_status": choice(
                        field.get("evidence_status"),
                        {"located", "unlocated", "not_found", "not_applicable"},
                    ),
                    "evidence_count": len(evidence),
                    "ocr_evidence_count": sum(e.get("source") == "ocr" for e in evidence),
                    "method": choice(field.get("method"), {"rule", "ocr", "llm", "vlm"}),
                }
            row["fields"] = output
            row["field_rows_missing"] = (
                [name for name in FIELDS if name not in output]
                if row["doc_type_guess"] == "contract"
                else []
            )
        boq = self.get(f"/documents/{did}/boq-lines", "boq_lines")
        if isinstance(boq, dict):
            lines = boq.get("lines", [])
            row["boq_line_count"] = len(lines)
            row["boq_item_count"] = sum(line.get("row_kind") == "item" for line in lines)
            row["boq_items_with_item_code"] = sum(
                line.get("row_kind") == "item" and bool(line.get("item_code")) for line in lines
            )
            row["boq_row_kinds"] = dict(
                Counter(
                    choice(line.get("row_kind"), {"item", "subtotal", "vat", "total", "other"})
                    for line in lines
                )
            )
            row["boq_rows_with_bbox"] = sum(bool(line.get("row_bbox")) for line in lines)
            row["boq_rows_with_all_numeric_values"] = sum(
                all(
                    line.get(field) is not None
                    for field in ("quantity", "unit_price", "line_total")
                )
                for line in lines
            )
        row["api_errors"] = self.errors[before:]
        if row["api_errors"]:
            row["collection_status"] = "partial_api_error"
        return row


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = {"all": rows}
    for row in rows:
        key = row["doc_type_guess"] + "/" + row["language_guess"]
        groups.setdefault(key, []).append(row)
    result = {}
    for key, members in groups.items():
        times = [
            r["queue_inclusive_elapsed_s"]
            for r in members
            if r.get("queue_inclusive_elapsed_s") is not None
        ]
        result[key] = {
            "documents": len(members),
            "collection_status": dict(Counter(r["collection_status"] for r in members)),
            "job_status": dict(Counter(r.get("job_status", "unavailable") for r in members)),
            "language_detected": dict(
                Counter(r.get("language_detected", "unavailable") for r in members)
            ),
            "index_status": dict(Counter(r.get("index_status", "unavailable") for r in members)),
            "pages_observed": sum(r.get("pages_observed", 0) for r in members),
            "scanned_pages": sum(r.get("scanned_pages", 0) for r in members),
            "boq_line_count": sum(r.get("boq_line_count", 0) for r in members),
            "boq_documents_without_lines": sum(
                r.get("boq_line_count") == 0 and r["doc_type_guess"] == "boq" for r in members
            ),
            "elapsed_sample_n": len(times),
            "queue_inclusive_elapsed_median_s": median(times) if times else None,
            "queue_inclusive_elapsed_max_s": max(times) if times else None,
            "field_presence": {
                name: dict(
                    Counter(
                        "row_missing"
                        if name not in r.get("fields", {})
                        else "found"
                        if r["fields"][name]["found"]
                        else "not_found"
                        for r in members
                        if r["doc_type_guess"] == "contract"
                    )
                )
                for name in FIELDS
            },
            "failed_stages": dict(
                Counter(
                    stage["stage"]
                    for r in members
                    for stage in r.get("stages", [])
                    if stage["status"] == "failed"
                )
            ),
        }
    return result


def collect(
    client: httpx.Client, manifest: list[dict[str, Any]], state: dict[str, Any], project_id: str
) -> dict[str, Any]:
    project_id = uid(project_id)
    collector = Collector(client)
    project = collector.get(f"/projects/{project_id}", "project")
    if not isinstance(project, dict) or project.get("allow_hosted_llm") is not False:
        raise ValueError("project unavailable or hosted processing is enabled")
    mappings = state.get("documents", {})
    rows = [
        collector.document(source, mappings.get(source["id"], {}), project_id)
        for source in manifest
    ]
    findings = collector.findings(project_id)
    per_document = findings.pop("by_document")
    for row in rows:
        row["validation_by_rule"] = per_document.get(row.get("document_id"), {})
    return {
        "schema_version": 1,
        "collected_at": datetime.now(UTC).isoformat(),
        "project_id": project_id,
        "method": "read_only_local_api_product_test_without_gold",
        "notes": [
            "Field presence is not correctness or accuracy.",
            "Missing API data and unfinished jobs are not successful zero-valued results.",
            "Elapsed is queue-inclusive job creation to finish, not CPU-only processing time.",
            "OCR stages and evidence are observed; per-page OCR completion is unavailable.",
            "Project-level comparisons are not assigned to individual documents.",
        ],
        "documents": rows,
        "aggregates": aggregate(rows),
        "validation": findings,
        "api_errors": collector.errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-id")
    args = parser.parse_args()
    try:
        state = json.loads((DATA / "API_STATE.json").read_text())
        manifest = [
            json.loads(line)
            for line in (DATA / "MANIFEST.jsonl").read_text().splitlines()
            if line.strip()
        ]
        project_id = args.project_id or state["project_id"]
        token = os.environ.get("QURYLYS_API_TOKEN")
        if not token:
            # Settings loads only local configuration; no database/model initialization.
            from qurylys.core.config import Settings

            secret = Settings(_env_file=ROOT / "backend" / ".env").api_token
            token = secret.get_secret_value() if secret else None
        headers = {"Authorization": "Bearer " + token} if token else {}
        with httpx.Client(
            timeout=60, headers=headers, trust_env=False, follow_redirects=False
        ) as client:
            result = collect(client, manifest, state, project_id)
        DATA.mkdir(parents=True, exist_ok=True)
        temporary = DATA / "API_METRICS.json.tmp"
        temporary.write_text(json.dumps(result, ensure_ascii=True, indent=2) + "\n")
        temporary.replace(DATA / "API_METRICS.json")
        print(
            json.dumps(
                {"documents": len(result["documents"]), "api_errors": len(result["api_errors"])}
            )
        )
        return 0
    except (ValueError, KeyError, TypeError, OSError):
        print(
            "Collection failed: check local input structure, project safety, and API availability."
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
