"""Extraction review flags: persistence DTO and the deterministic findings they raise."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from test_pymupdf_runner import _inspection
from test_rules_contract import extract

from qurylys.document_processing import pipeline
from qurylys.extraction.models import ExtractedField, FieldStatus
from qurylys.jobs.pymupdf_runner import adapt
from qurylys.validation.config import ValidationConfig
from qurylys.validation.messages import PROHIBITED_STEMS, render
from qurylys.validation.model import ContractDoc
from qurylys.validation.rules import contract_findings, evaluate

CFG = ValidationConfig()
FLAGGED = ("amount_words_mismatch", "needs_review", "amount_words_value:3480500")


def _ev(page: int) -> dict[str, Any]:
    return {"document_id": "d", "page_no": page, "bbox": [1, 2, 3, 4], "label": "x", "text": "t"}


def _doc(**kw: Any) -> ContractDoc:
    return ContractDoc(uuid.uuid4(), "c.pdf", **kw)


def test_adapt_carries_field_flags() -> None:
    f = ExtractedField(
        field_name="total_amount",
        value_type="decimal",
        status=FieldStatus.FOUND,
        raw_value="3480",
        normalized_value="3480",
        flags=("ocr_low_quality", "match:fuzzy"),
    )
    out = adapt(
        pipeline.PipelineResult(
            status=pipeline.PipelineStatus.COMPLETED, inspection=_inspection(), fields=[f]
        )
    )
    assert out.fields[0].flags == ("ocr_low_quality", "match:fuzzy")


def test_extraction_records_the_spoken_value_in_a_flag() -> None:
    got = extract(
        "Общая стоимость 3480,50 (три миллиона четыреста восемьдесят тысяч пятьсот) тенге"
    )
    amount = got["total_amount"]
    assert "amount_words_mismatch" in amount.flags
    assert "amount_words_value:3480500" in amount.flags
    assert amount.normalized_value == "3480.50"  # the digits are never rewritten


def test_amount_words_mismatch_finding_uses_decimals() -> None:
    fid = uuid.uuid4()
    doc = _doc(
        total_amount=Decimal("3480.50"),
        field_ids={"total_amount": fid},
        evidence={"total_amount": [_ev(2)]},
        field_flags=(("total_amount", FLAGGED),),
    )
    (f,) = [
        x for x in contract_findings(doc, CFG) if x.rule_id == "contract.amount_words_mismatch.v1"
    ]
    assert (f.category, f.severity) == ("requires_review", "warning")
    assert f.expected == Decimal("3480500") and f.actual == Decimal("3480.50")
    assert f.field_ids == (fid,) and f.affected_fields == ("total_amount",)
    assert "3 480,50" in f.explanation and "3 480 500" in f.explanation
    assert not any(s in f.explanation.lower() for s in PROHIBITED_STEMS)


def test_ocr_low_quality_and_fuzzy_findings_are_info() -> None:
    doc = _doc(
        contract_number="15/СМР",
        field_ids={"contract_number": uuid.uuid4(), "currency": uuid.uuid4()},
        evidence={"contract_number": [_ev(3)]},
        field_flags=(
            ("contract_number", ("ocr_low_quality",)),
            ("currency", ("match:fuzzy",)),
            ("customer", ("match:folded",)),
        ),
    )
    got = {f.rule_id: f for f in contract_findings(doc, CFG)}
    low = got["field.ocr_low_quality.v1"]
    assert (low.category, low.severity) == ("requires_review", "info")
    assert low.details == {"field": "contract_number", "flag": "ocr_low_quality", "page_no": 3}
    assert "страницы 3" in low.explanation
    fuzzy = got["field.fuzzy_match.v1"]
    assert (fuzzy.severity, fuzzy.affected_fields) == ("info", ("currency",))
    assert len(got) == 2  # match:folded alone raises nothing


def test_no_flags_no_findings_and_fingerprint_is_stable() -> None:
    assert contract_findings(_doc(), CFG) == []
    doc = _doc(field_flags=(("total_amount", FLAGGED),), total_amount=Decimal("1"))
    a = [f.fingerprint() for f in contract_findings(doc, CFG)]
    b = [f.fingerprint() for f in contract_findings(doc, CFG)]
    assert a == b and len(a) == 1


def test_inputs_hash_changes_with_flags_only_when_present() -> None:
    base = _doc()
    flagged = ContractDoc(base.document_id, base.name, field_flags=(("x", ("ocr_low_quality",)),))
    assert evaluate([], [base]).inputs_hash != evaluate([], [flagged]).inputs_hash


def test_messages_render() -> None:
    assert "x" in render("field.fuzzy_match", field="x")
