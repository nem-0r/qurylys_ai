"""Homoglyph guard for contract numbers (OCR benchmark: 15/СМР-2025 read as 15/CMP-2025)."""

from __future__ import annotations

import uuid

import pytest
from test_rules_contract import extract

from qurylys.extraction.rules.contract import HOMOGLYPH_FLAG, homoglyph_candidate
from qurylys.validation.config import ValidationConfig
from qurylys.validation.model import ContractDoc
from qurylys.validation.rules import contract_findings

LATIN = "15/CMP-2025"  # Latin C, M, P
CYRILLIC = "15/СМР-2025"  # Cyrillic С, М, Р


def test_latin_lookalikes_are_flagged_but_never_rewritten() -> None:
    f = extract(f"ДОГОВОР ПОДРЯДА № {LATIN}")["contract_number"]
    assert f.raw_value == LATIN
    assert f.normalized_value == LATIN  # the value is NOT silently rewritten
    assert f.normalized_candidate == CYRILLIC
    assert f.flags == (HOMOGLYPH_FLAG,)
    assert f.evidence is not None and f.evidence.text_span == LATIN


def test_clean_cyrillic_number_has_no_flag() -> None:
    f = extract(f"ДОГОВОР ПОДРЯДА № {CYRILLIC}")["contract_number"]
    assert f.normalized_value == CYRILLIC
    assert f.flags == () and f.normalized_candidate is None


def test_mixed_script_token_is_flagged() -> None:
    mixed = "15/СMР-2025"  # Cyrillic С, Latin M, Cyrillic Р
    f = extract(f"ДОГОВОР № {mixed}")["contract_number"]
    assert f.raw_value == mixed and f.flags == (HOMOGLYPH_FLAG,)
    assert f.normalized_candidate == CYRILLIC


@pytest.mark.parametrize("token", ["33-2025", "12/ABC-D", "FD-12", "2025"])
def test_genuine_latin_or_digit_tokens_are_not_flagged(token: str) -> None:
    assert homoglyph_candidate(token) is None


def test_candidate_maps_both_cases() -> None:
    assert homoglyph_candidate("aBc") == "аВс"
    assert homoglyph_candidate("XOT") == "ХОТ"


def number_doc(value: str | None) -> ContractDoc:
    fid = uuid.uuid4()
    return ContractDoc(
        uuid.uuid4(),
        "c.pdf",
        contract_number=value,
        field_ids={"contract_number": fid},
        evidence={
            "contract_number": [
                {
                    "document_id": str(uuid.uuid4()),
                    "page_no": 1,
                    "bbox": [1, 2, 30, 14],
                    "label": "contract_number",
                    "text": value,
                }
            ]
        },
    )


def test_homoglyph_becomes_a_review_finding_with_both_values() -> None:
    doc = number_doc(LATIN)
    (f,) = contract_findings(doc, ValidationConfig())
    assert (f.category, f.severity) == ("requires_review", "warning")
    assert f.rule_id == "contract.number_homoglyph.v1"
    assert f.details == {"flag": "homoglyph_suspected", "raw": LATIN, "candidate": CYRILLIC}
    assert LATIN in f.explanation and CYRILLIC in f.explanation and "не изменено" in f.explanation
    assert f.field_ids == (doc.field_ids["contract_number"],)
    assert f.evidence and f.affected_fields == ("contract_number",)


def test_reviewer_correction_clears_the_finding() -> None:
    assert contract_findings(number_doc(CYRILLIC), ValidationConfig()) == []
    assert contract_findings(number_doc(None), ValidationConfig()) == []
