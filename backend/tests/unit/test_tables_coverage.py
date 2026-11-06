"""Structured 'pages not read for tables' set: producer, codec and legacy-message fallback."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from qurylys.core.table_coverage import (
    build_coverage,
    legacy_unread_pages,
    to_ranges,
    unread_pages,
)
from qurylys.document_processing.tables import extract_tables
from qurylys.jobs.pymupdf_runner import extract_boq
from qurylys.jobs.runner import PageOutput, PipelineOutput

CAP_MSG = (
    "limit_exceeded: table_page_cap: only the first 200 of 205 pages were scanned for tables "
    "(5 skipped; limit 200, configurable via QURYLYS_TABLE_MAX_PAGES)"
)
SCANNED_MSG = (
    "unsupported: scanned page(s) [4, 36, 41] not read for tables (OCR table geometry is not "
    "supported); the BoQ is incomplete"
)
NUMERIC_MSG = (
    "numeric_out_of_range: 2 cell(s) in 1 row(s) exceed the stored precision (quantity=2); "
    "values rejected, raw text kept, other rows unaffected"
)


def _pdf(path: Path, pages: int) -> Path:
    doc = pymupdf.open()
    for i in range(pages):
        doc.new_page().insert_text((72, 72), f"page {i + 1}")
    doc.save(path)
    doc.close()
    return path


def test_ranges_roundtrip() -> None:
    assert to_ranges([5, 1, 2, 3, 9, 9]) == [[1, 3], [5, 5], [9, 9]]
    assert unread_pages(build_coverage([5, 1, 2, 3])) == frozenset({1, 2, 3, 5})
    assert unread_pages(build_coverage([])) == frozenset()


@pytest.mark.parametrize(
    "bad",
    [None, "x", {}, {"unread_ranges": "1"}, {"unread_ranges": [[3, 1]]}, {"unread_ranges": [[1]]}],
)
def test_malformed_coverage_is_unknown(bad: object) -> None:
    assert unread_pages(bad) is None


def test_cap_pages_are_recorded_structurally(tmp_path: Path) -> None:
    res = extract_tables(_pdf(tmp_path / "a.pdf", 5), max_pages=3)
    assert res.pages_skipped == 2
    assert sorted(res.unread_pages) == [4, 5]


def test_extract_boq_stores_coverage_with_scanned_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QURYLYS_TABLE_MAX_PAGES", "3")
    pdf = _pdf(tmp_path / "b.pdf", 5)
    pages = tuple(
        PageOutput(
            page_no=n,
            width=1,  # type: ignore[arg-type]
            height=1,  # type: ignore[arg-type]
            rotation=0,
            has_text_layer=n != 2,
            text_char_count=10,
            is_probably_scanned=n == 2,
        )
        for n in range(1, 6)
    )
    out = extract_boq(
        pdf,
        PipelineOutput(pages=pages, fields=(), pipeline_version="t"),
        ocr_text={2: "№ Наименование Ед. изм. Кол-во Цена Сумма"},
    )
    assert "tables" in out.stage_errors
    assert out.tables_coverage is not None
    assert "scanned page(s) [2]" in out.stage_errors["tables"]
    assert unread_pages(out.tables_coverage) == frozenset({2, 4, 5})


def test_legacy_messages_are_parsed() -> None:
    assert legacy_unread_pages(CAP_MSG) == frozenset(range(201, 206))
    assert legacy_unread_pages(SCANNED_MSG) == frozenset({4, 36, 41})
    both = "; ".join((CAP_MSG, NUMERIC_MSG, SCANNED_MSG))
    assert legacy_unread_pages(both) == frozenset(range(201, 206)) | {4, 36, 41}


@pytest.mark.parametrize(
    "msg",
    [
        "RuntimeError: extractor crashed",
        "",
        NUMERIC_MSG,  # nothing about unread pages
        CAP_MSG + "; page 7: limit_exceeded: table time budget exhausted",
        "page 3: ValueError: boom; " + SCANNED_MSG,
    ],
)
def test_legacy_unknown_reasons_are_none(msg: str) -> None:
    assert legacy_unread_pages(msg) is None
