"""Finding #12: a BoQ that is only partly read must surface as a stage error (PARTIAL)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pymupdf

from qurylys.document_processing.tables import extract_tables
from qurylys.jobs.pymupdf_runner import extract_boq
from qurylys.jobs.runner import PageOutput, PipelineOutput

SYN = Path(__file__).resolve().parents[3] / "datasets" / "synthetic"
HEADER = "№ Наименование Ед. изм. Кол-во Цена Сумма"


def _blank_pdf(path: Path, pages: int) -> Path:
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    for _ in range(pages):
        doc.new_page(width=595, height=842)
    doc.save(path)
    return path


def _page(no: int, *, scanned: bool) -> PageOutput:
    return PageOutput(
        page_no=no, width=Decimal(595), height=Decimal(842), rotation=0,
        has_text_layer=not scanned, is_probably_scanned=scanned,
    )  # fmt: skip


def _output(*pages: PageOutput) -> PipelineOutput:
    return PipelineOutput(pages=pages, fields=(), pipeline_version="t")


def test_page_limit_is_reported_not_silent(tmp_path: Path) -> None:
    pdf = _blank_pdf(tmp_path / "long.pdf", 201)
    result = extract_tables(pdf)
    assert result.pages_scanned == 200
    assert any("limit_exceeded" in e and "200" in e and "201" in e for e in result.errors)


def test_full_coverage_has_no_error(tmp_path: Path) -> None:
    assert extract_tables(_blank_pdf(tmp_path / "ok.pdf", 3)).errors == []


def test_page_limit_becomes_a_tables_stage_error(tmp_path: Path) -> None:
    out = extract_boq(_blank_pdf(tmp_path / "long.pdf", 201), _output(_page(1, scanned=False)))
    assert "limit_exceeded" in out.stage_errors["tables"]


def test_scanned_boq_pages_are_a_tables_stage_error() -> None:
    out = extract_boq(
        SYN / "contract_ru.pdf", _output(_page(1, scanned=True)), ocr_text={1: HEADER}
    )
    assert "scanned" in out.stage_errors["tables"] and "1" in out.stage_errors["tables"]
    assert out.boq_lines == ()


def test_scanned_non_boq_document_is_not_flagged() -> None:
    out = extract_boq(
        SYN / "contract_ru.pdf", _output(_page(1, scanned=True)), ocr_text={1: "Договор подряда"}
    )
    assert "tables" not in out.stage_errors
