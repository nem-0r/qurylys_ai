"""Persisted post-LLM snapshots; no models, database writes or product publication."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from qurylys.db.models import DocumentPage, ExtractedField, FieldEvidence
from qurylys.extraction.models import ExtractedField as Snapshot
from qurylys.jobs import vision_publication as publication


@pytest.fixture
def stored():
    document_id, generation_id = uuid4(), uuid4()
    row = ExtractedField(
        extraction_run_id=generation_id,
        field_name="total_amount",
        value_type="decimal",
        method="llm",
        raw_value="00123.4500",
        normalized_value="00123.4500",
        normalized_decimal=Decimal("123.4500"),
        evidence_status="unlocated",
        flags=["needs_review"],
        rule_id="synthetic-llm-v1",
    )
    return row, document_id, generation_id


def snapshot(stored, rows=None):
    row, document_id, generation_id = stored
    return publication.snapshot_vision_fields(
        [row] if rows is None else rows,
        document_id=document_id,
        generation_id=generation_id,
    )


@pytest.mark.parametrize("method", ["llm", "vlm"])
def test_post_llm_methods_are_preserved_without_digit_rewriting(stored, method):
    row, _, _ = stored
    row.method = method
    current = snapshot(stored)
    assert current[0].method == method
    assert current[0].normalized_value == "00123.4500"
    assert current[0].raw_value == row.raw_value
    assert current[0].flags == ("needs_review",)
    assert current[0].rule_id == row.rule_id
    assert publication._matches(row, current[0])
    row.flags.append("later")
    assert current[0].flags == ("needs_review",)


@pytest.mark.parametrize("method", ["llm", "vlm"])
def test_model_method_is_valid_in_roundtripped_input_contract(method):
    data = Snapshot.not_found("currency", "currency").model_dump()
    data.update(method=method, status="found", raw_value="KZT", normalized_value="KZT")
    item = Snapshot.model_validate(data)
    assert Snapshot.model_validate_json(item.model_dump_json()) == item


def test_located_llm_keeps_independent_ocr_geometry(stored):
    row, document_id, _ = stored
    page = DocumentPage(
        document_id=document_id,
        page_no=2,
        width=Decimal("595.28"),
        height=Decimal("841.89"),
    )
    row.evidence_status = "located"
    row.evidence = [
        FieldEvidence(
            page=page,
            source="ocr",
            bbox=[Decimal("12.34"), Decimal("50.00"), Decimal("80.90"), Decimal("62.34")],
            text_span="00123.4500",
            char_start=10,
            char_end=20,
        )
    ]
    item = snapshot(stored)[0]
    assert item.evidence.source == "ocr"
    assert item.evidence.page_no == 2
    assert item.evidence.bbox == (12.34, 50, 80.9, 62.34)
    assert publication._matches(row, item, document_id=document_id)


@pytest.mark.parametrize(
    "change",
    [
        "generation",
        "duplicate",
        "method",
        "type",
        "status",
        "missing_residue",
        "found_null",
        "decimal",
        "date_residue",
        "unexpected_evidence",
        "located_empty",
    ],
)
def test_incoherent_persisted_snapshots_are_refused(stored, change):
    row, _, _ = stored
    rows = [row]
    if change == "generation":
        row.extraction_run_id = uuid4()
    elif change == "duplicate":
        rows.append(row)
    elif change == "method":
        row.method = "guessed"
    elif change == "type":
        row.value_type = "string"
    elif change == "status":
        row.evidence_status = "unknown"
    elif change == "missing_residue":
        row.evidence_status = "not_applicable"
    elif change == "found_null":
        row.raw_value = row.normalized_value = row.normalized_decimal = None
    elif change == "decimal":
        row.normalized_decimal = Decimal("123.45") + 1
    elif change == "date_residue":
        row.normalized_date = date(2026, 11, 13)
    elif change == "unexpected_evidence":
        row.evidence = [FieldEvidence()]
    elif change == "located_empty":
        row.evidence_status = "located"
    with pytest.raises(ValueError, match="vision persisted fields mismatch"):
        snapshot(stored, rows)


def test_missing_rows_never_fabricate_not_found_fields(stored):
    assert snapshot(stored, []) == ()
    row = stored[0]
    row.evidence_status = "not_applicable"
    row.raw_value = row.normalized_value = row.normalized_decimal = None
    assert snapshot(stored)[0].status == "not_found"


@pytest.mark.parametrize(
    "name,vtype,normalized,expected",
    [
        (
            "customer",
            "party",
            '{"legal_form":"TOO","name":"Synthetic"}',
            {"legal_form": "TOO", "name": "Synthetic"},
        ),
        (
            "completion_deadline",
            "deadline",
            '{"kind":"duration","days":30}',
            {"kind": "duration", "days": 30},
        ),
        ("contract_date", "date", "2026-11-13", "2026-11-13"),
    ],
)
def test_structures_and_dates_preserve_post_llm_prediction(
    stored, name, vtype, normalized, expected
):
    row = stored[0]
    row.field_name, row.value_type = name, vtype
    row.normalized_value = normalized
    row.normalized_decimal = None
    row.normalized_date = date(2026, 11, 13) if vtype == "date" else None
    item = snapshot(stored)[0]
    assert item.normalized_value == expected
    assert publication._matches(row, item)
    if isinstance(item.normalized_value, dict):
        item.normalized_value["changed"] = True
        assert row.normalized_value == normalized


@pytest.mark.parametrize(
    "invalid", ['["Synthetic"]', '"Synthetic"', "null", "private-invalid-json"]
)
def test_structured_field_errors_do_not_echo_private_values(stored, invalid):
    row = stored[0]
    row.field_name, row.value_type = "customer", "party"
    row.normalized_value = invalid
    row.normalized_decimal = None
    with pytest.raises(ValueError) as exc:
        snapshot(stored)
    assert str(exc.value) == "vision persisted fields mismatch"
    assert exc.value.__suppress_context__
