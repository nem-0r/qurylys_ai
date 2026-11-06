"""Real Tesseract on image-only copies of synthetic estimates: rows, numbers, arithmetic.

Synthetic renders are an upper bound for real scans; this is a regression guard, not a quality
claim (real-file numbers are measured locally and reported separately).
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pymupdf
import pytest

from qurylys.document_processing import pipeline
from qurylys.document_processing.ocr.tesseract import TesseractCli
from qurylys.document_processing.tables import extract_tables
from qurylys.extraction.rules.boq import build_boq_lines
from qurylys.jobs.pymupdf_runner import adapt, extract_boq

RP = Path(__file__).resolve().parents[3] / "datasets" / "synthetic" / "real_patterns"
ENGINE = TesseractCli()


def make_scan(src: Path, dst: Path, dpi: int = 200) -> Path:
    """Image-only copy of ``src`` (grayscale PNG per page inserted into a new PDF)."""
    out = pymupdf.open()
    with pymupdf.open(src) as d:
        for p in d:
            pix = p.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
            page = out.new_page(width=p.rect.width, height=p.rect.height)
            page.insert_image(page.rect, stream=pix.tobytes("png"))
    out.save(dst, deflate=True)
    out.close()
    return dst


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not ENGINE.is_available(), reason="tesseract or var/tessdata missing"),
    pytest.mark.skipif(
        not all(
            (ENGINE.tessdata_dir / f"{c}.traineddata").is_file() for c in ("kaz", "rus", "eng")
        ),
        reason="kaz/rus/eng traineddata missing",
    ),
]


@pytest.mark.parametrize("name", ["rp_unit_overflow.pdf", "rp_multiline_header_item.pdf"])
def test_real_tesseract_table_rows_match_source(name: str, tmp_path: Path) -> None:
    src = RP / name
    scan = make_scan(src, tmp_path / "scan.pdf")
    assert scan.stat().st_size < 300_000
    expected = build_boq_lines(extract_tables(src).tables)
    result = pipeline.run(scan, ocr_engine=ENGINE)
    out = extract_boq(scan, adapt(result), ocr_text={1: "x"}, ocr_boxes=result.ocr_word_boxes)
    got = list(out.boq_lines)
    assert got and all(g.method == "ocr" and "source:ocr" in g.flags for g in got)

    def key(r: object) -> tuple[object, ...]:
        return (r.item_code, r.quantity, r.unit_price, r.line_total)  # type: ignore[attr-defined]

    exact = len({key(g) for g in got} & {key(e) for e in expected})
    assert exact >= 0.9 * len(expected)  # OCR tolerance: at most 10% of rows may differ
    assert len(got) <= len(expected) + max(1, len(expected) // 10)  # no flood of junk rows
    with_all = [g for g in got if g.quantity and g.unit_price and g.line_total]
    assert with_all
    consistent = [
        g for g in with_all
        if abs(g.quantity * g.unit_price - g.line_total) <= Decimal("0.01") * g.line_total  # type: ignore[operator]
    ]  # fmt: skip
    assert len(consistent) >= 0.9 * len(with_all)


@pytest.fixture(autouse=True)
def _opt_in_ocr_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    """OCR tables are experimental and OFF by default; these tests opt in explicitly.
    A test that sets its own cap overrides this (monkeypatch.setenv runs later)."""
    monkeypatch.setenv("QURYLYS_OCR_TABLE_MAX_PAGES", "30")
