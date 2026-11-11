"""Plain input/output records of the pure validation layer (no database access)."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

Evidence = dict[str, Any]  # {document_id, page_no, bbox, label, text, page_width, page_height}


@dataclass(frozen=True)
class LineIn:
    row_index: int
    row_kind: str
    page_no: int
    item_code: str | None
    description: str | None
    unit_raw: str | None
    unit_normalized: str | None
    quantity: Decimal | None
    unit_price: Decimal | None
    line_total: Decimal | None
    quantity_raw: str | None
    unit_price_raw: str | None
    line_total_raw: str | None
    section: str | None
    flags: tuple[str, ...]
    row_bbox: tuple[float, float, float, float]
    cells: dict[str, Any]  # role -> {text, bbox, page_no}
    boq_line_id: uuid.UUID | None = None

    @property
    def code(self) -> str:
        return self.item_code or f"#{self.row_index}"


SUMMARY_SCHEMA_FLAG = "table_schema:summary"


@dataclass(frozen=True)
class BoqDoc:
    document_id: uuid.UUID
    name: str
    lines: tuple[LineIn, ...]
    page_dims: dict[int, tuple[float, float]] = field(default_factory=dict)

    def without_summary_rows(self) -> BoqDoc:
        """The document minus rows read from cost-summary tables (сводный сметный расчет,
        объектная смета). Their totals are chapter / object sums in other units (often thousand
        tenge), so they never take part in item-sum, subtotal, VAT or contract comparisons."""
        kept = tuple(ln for ln in self.lines if SUMMARY_SCHEMA_FLAG not in ln.flags)
        if len(kept) == len(self.lines):
            return self
        return BoqDoc(self.document_id, self.name, kept, self.page_dims)


@dataclass(frozen=True)
class ContractDoc:
    document_id: uuid.UUID
    name: str
    contract_number: str | None = None  # current value (latest review applied)
    contract_date: date | None = None
    total_amount: Decimal | None = None
    currency: str | None = None
    deadline: dict[str, Any] | None = None
    field_ids: dict[str, uuid.UUID] = field(default_factory=dict)
    evidence: dict[str, list[Evidence]] = field(default_factory=dict)
    # (field_name, current value) of model-extracted fields whose source was not found in the
    # document and that no human has reviewed yet.
    llm_unlocated: tuple[tuple[str, str | None], ...] = ()
    # A document of unknown/other type that only carries model-extracted fields to be reviewed:
    # it gets per-field findings but never takes part in the contract<->BoQ comparison.
    supplementary: bool = False
    # (field_name, flags) of fields that carry extraction review flags and that no human has
    # reviewed yet (a review settles the question, as for llm_unlocated).
    field_flags: tuple[tuple[str, tuple[str, ...]], ...] = ()


@dataclass(frozen=True)
class FindingDraft:
    rule_id: str
    subject_key: str  # unique per validation run
    category: str
    severity: str
    explanation: str
    document_id: uuid.UUID | None = None
    expected: Decimal | None = None
    actual: Decimal | None = None
    details: dict[str, Any] = field(default_factory=dict)
    affected_fields: tuple[str, ...] = ()
    affected_lines: tuple[int, ...] = ()
    evidence: tuple[Evidence, ...] = ()
    line_ids: tuple[uuid.UUID, ...] = ()
    field_ids: tuple[uuid.UUID, ...] = ()

    def fingerprint(self) -> str:
        """Hash of what the finding says; unchanged data gives an unchanged fingerprint."""
        payload = {
            "rule_id": self.rule_id,
            "subject_key": self.subject_key,
            "category": self.category,
            "severity": self.severity,
            "expected": str(self.expected) if self.expected is not None else None,
            "actual": str(self.actual) if self.actual is not None else None,
            "details": self.details,
        }
        blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha256(blob.encode()).hexdigest()


@dataclass
class EvalResult:
    drafts: list[FindingDraft] = field(default_factory=list)
    failed_groups: list[str] = field(default_factory=list)
    inputs_hash: str = ""
