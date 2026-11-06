"""Contract annex tables must not become BoQ lines; junk rows and weak tables are rejected."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from qurylys.document_processing.tables import extract_tables
from qurylys.document_processing.tables.extract import (
    LOW_CONFIDENCE,
    MIN_PRICED_SHARE_LOW_CONFIDENCE,
    Cell,
    TableRow,
    _gate_schema,
)
from qurylys.extraction.rules.boq import (
    BOQ_LINES_SKIPPED_NOTE,
    BoqLineRecord,
    build_boq_lines,
    lines_for_doc_type,
)
from qurylys.jobs.runner import PageOutput, PipelineOutput
from qurylys.jobs.service import _apply_boq_policy

RP = Path(__file__).resolve().parents[3] / "datasets" / "synthetic" / "real_patterns"


def _line(conf: float, schema: str = "item") -> BoqLineRecord:
    rec = build_boq_lines(extract_tables(RP / "rp_group_header_estimate.pdf").tables)[0]
    return replace(rec, flags=(f"table_schema:{schema}", f"column_confidence:{conf:.2f}"))


def _row(*texts: str) -> TableRow:
    return TableRow(1, tuple(Cell(t, None) for t in texts), (0.0, 0.0, 1.0, 1.0))


def test_prose_quantity_rows_are_not_items() -> None:
    lines = build_boq_lines(extract_tables(RP / "rp_prose_quantity_rows.pdf").tables)
    assert [ln.item_code for ln in lines if ln.row_kind == "item"] == ["АБ-1", "АБ-3"]
    assert not any("unparseable:quantity" in ln.flags for ln in lines)


def test_low_confidence_table_needs_priced_rows() -> None:
    roles = {0: "row_no", 1: "description", 2: "quantity", 3: "unit_price", 4: "line_total"}
    prose = [_row("1", "лот", "строительство инженерных сетей по адресу", "", "")] * 4
    priced = [_row("1", "лот", "10", "5,00", "50,00"), *prose[:3]]  # 25% of rows
    assert MIN_PRICED_SHARE_LOW_CONFIDENCE == 0.25
    assert _gate_schema("item", roles, prose, 0.31) == "unrelated"
    assert _gate_schema("item", roles, priced, 0.31) == "item"
    # a confident header is not subject to the extra gate
    assert _gate_schema("item", roles, prose[:2], LOW_CONFIDENCE) == "item"


@pytest.mark.parametrize("doc_type", ["contract", "other"])
def test_non_boq_doc_types_keep_no_lines(doc_type: str) -> None:
    kept, note = lines_for_doc_type([_line(1.0), _line(0.4)], doc_type)
    assert kept == () and note is not None and note.startswith(BOQ_LINES_SKIPPED_NOTE)


def test_boq_keeps_all_and_unknown_needs_confident_item_schema() -> None:
    lines = [_line(1.0), _line(0.4), _line(0.9, "quantity_statement")]
    assert lines_for_doc_type(lines, "boq") == (tuple(lines), None)
    kept, note = lines_for_doc_type(lines, "unknown")
    assert kept == (lines[0],) and note is not None
    assert lines_for_doc_type([lines[0]], "unknown") == ((lines[0],), None)


def test_policy_is_a_note_not_an_error() -> None:
    out = PipelineOutput(
        pages=(PageOutput(1, 1, 1, 0, True, 1),),  # type: ignore[arg-type]
        fields=(),
        pipeline_version="t",
        boq_lines=(_line(1.0),),
        stage_errors={"tables": "numeric_out_of_range: 1 cell(s) in 1 row(s) x"},
    )
    res = _apply_boq_policy(out, "contract")
    assert res.boq_lines == () and not res.stage_errors
    assert res.stage_notes["tables"].startswith(BOQ_LINES_SKIPPED_NOTE)
    assert _apply_boq_policy(out, "boq") is out
