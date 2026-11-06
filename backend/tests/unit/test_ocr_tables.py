"""Scanned pages read for tables from OCR word boxes (fake engine, no Tesseract needed).

The fake engine "recognizes" the words of the synthetic source PDF, so the tests pin the
geometry (pixels -> points -> borderless extractor), provenance flags and bounds. Real Tesseract
runs in tests/integration/test_ocr_tables_real.py.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pymupdf
import pytest

from qurylys.document_processing import pipeline
from qurylys.document_processing.ocr.base import OcrLine, OcrPage, OcrWord
from qurylys.document_processing.ocr.preprocess import decode_gray
from qurylys.document_processing.tables import extract_tables
from qurylys.document_processing.tables.extract import Word, ocr_table_page_cap
from qurylys.extraction.rules.boq import build_boq_lines
from qurylys.jobs.pymupdf_runner import adapt, extract_boq

RP = Path(__file__).resolve().parents[3] / "datasets" / "synthetic" / "real_patterns"
SRC = RP / "rp_multiline_header_item.pdf"


def make_scan(src: Path, dst: Path, dpi: int = 200) -> Path:
    """Image-only copy of ``src`` (grayscale PNG per page inserted into a new PDF)."""
    out = pymupdf.open()
    with pymupdf.open(src) as d:
        for p in d:
            pix = p.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
            np_ = out.new_page(width=p.rect.width, height=p.rect.height)
            np_.insert_image(np_.rect, stream=pix.tobytes("png"))
    out.save(dst, deflate=True)
    out.close()
    return dst


class SourceWordsEngine:
    """Returns the text-layer words of ``src`` as OCR words (all pages share one reply per call
    order). ``low`` maps a word text to a lower confidence."""

    name = "fake"

    def __init__(
        self, src: Path, low: dict[str, float] | None = None, blank: set[int] | None = None
    ):
        self.low = low or {}
        self.blank = blank or set()
        with pymupdf.open(src) as d:
            self.pages = [
                [(w[:4], str(w[4])) for w in p.get_text("words")] + [(p.rect.width, "")] for p in d
            ]
        self.call = 0

    def recognize(self, image_png: bytes, langs: Sequence[str]) -> OcrPage:
        g = decode_gray(image_png)
        h, w = g.shape
        entries = self.pages[self.call]
        self.call += 1
        width_pt = entries[-1][0]
        s = w / width_pt
        words = [
            OcrWord(
                text=t,
                confidence=self.low.get(t, 95.0),
                bbox=(b[0] * s, b[1] * s, b[2] * s, b[3] * s),
                line_no=i,
            )
            for i, (b, t) in enumerate(entries[:-1])
            if (self.call - 1) not in self.blank
        ]
        lines = [
            OcrLine(text=x.text, confidence=x.confidence, bbox=x.bbox, words=[x], block_no=1)
            for x in words
        ]
        return OcrPage(width_px=w, height_px=h, engine="fake", languages=["ru"],
                       words=words, lines=lines)  # fmt: skip


def run_scan(
    tmp_path: Path, engine: SourceWordsEngine, **kw: object
) -> tuple[pipeline.PipelineResult, Path]:
    scan = make_scan(SRC, tmp_path / "scan.pdf")
    return pipeline.run(scan, ocr_engine=engine, ocr_deskew=False), scan


def source_rows() -> list[tuple[str | None, Decimal | None, Decimal | None, Decimal | None]]:
    return [
        (r.item_code, r.quantity, r.unit_price, r.line_total)
        for r in build_boq_lines(extract_tables(SRC).tables)
    ]


def test_scan_fixture_is_small_and_image_only(tmp_path: Path) -> None:
    scan = make_scan(SRC, tmp_path / "s.pdf")
    assert scan.stat().st_size < 300_000
    with pymupdf.open(scan) as d:
        assert all(p.get_text("words") == [] for p in d)


def test_scanned_pages_yield_rows_equal_to_source(tmp_path: Path) -> None:
    result, scan = run_scan(tmp_path, SourceWordsEngine(SRC))
    assert result.ocr_pages == [1, 2] and set(result.ocr_word_boxes) == {1, 2}
    out = extract_boq(scan, adapt(result), ocr_text={1: "x"}, ocr_boxes=result.ocr_word_boxes)
    got = [(r.item_code, r.quantity, r.unit_price, r.line_total) for r in out.boq_lines]
    assert got == source_rows()
    assert "tables" not in out.stage_errors  # every scanned page was read
    assert out.tables_coverage is None
    for ln in out.boq_lines:
        assert ln.method == "ocr" and "source:ocr" in ln.flags
        assert "ocr_low_confidence" not in ln.flags
        for cell in (c for c in ln.cells.values() if c.text):  # evidence = OCR word boxes
            assert cell.bbox is not None and 0 <= cell.bbox[0] < cell.bbox[2] <= 595.5


def test_low_confidence_numeric_cell_flags_only_that_row(tmp_path: Path) -> None:
    engine = SourceWordsEngine(SRC, low={"28 020,00": 30.0, "020,00": 30.0})
    result, scan = run_scan(tmp_path, engine)
    out = extract_boq(scan, adapt(result), ocr_boxes=result.ocr_word_boxes)
    flagged = [r.item_code for r in out.boq_lines if "ocr_low_confidence" in r.flags]
    assert flagged == ["АБ-01-002"]


def test_ocr_page_cap_keeps_unsupported_message_for_skipped_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QURYLYS_OCR_TABLE_MAX_PAGES", "1")
    assert ocr_table_page_cap() == 1
    result, scan = run_scan(tmp_path, SourceWordsEngine(SRC))
    out = extract_boq(scan, adapt(result), ocr_boxes=result.ocr_word_boxes)
    msg = out.stage_errors["tables"]
    assert "ocr_table_page_cap" in msg
    assert "scanned page(s) [2] not read for tables" in msg
    assert out.boq_lines  # page 1 was read


def test_page_without_usable_ocr_table_keeps_unsupported_message(tmp_path: Path) -> None:
    result, scan = run_scan(tmp_path, SourceWordsEngine(SRC, blank={1}))
    out = extract_boq(scan, adapt(result), ocr_boxes=result.ocr_word_boxes)
    assert "scanned page(s) [2] not read for tables" in out.stage_errors["tables"]
    assert out.tables_coverage == {"unread_ranges": [[2, 2]]}


def test_page_time_budget_marks_page_unread(tmp_path: Path) -> None:
    result, scan = run_scan(tmp_path, SourceWordsEngine(SRC))
    words = {n: [Word(w.text, w.bbox) for w in b] for n, b in result.ocr_word_boxes.items()}
    res = extract_tables(scan, ocr_words=words, ocr_page_seconds=-1.0)
    assert res.tables == [] and res.unread_pages == [1, 2]
    assert all("limit_exceeded" in e for e in res.errors)


def test_zero_cap_disables_ocr_tables(tmp_path: Path) -> None:
    result, scan = run_scan(tmp_path, SourceWordsEngine(SRC))
    words = {n: [Word(w.text, w.bbox) for w in b] for n, b in result.ocr_word_boxes.items()}
    res = extract_tables(scan, ocr_words=words, ocr_max_pages=0)
    assert res.tables == [] and res.ocr_pages_read == []


@pytest.mark.parametrize("tok", ["|", "¦", "||", "_", "\\", "[", "(", ".", ","])
def test_ruling_tokens_are_dropped(tok: str) -> None:
    from qurylys.document_processing.ocr.boxes import is_ruling_token

    assert is_ruling_token(tok)


@pytest.mark.parametrize("tok", ["-", "–", "12", "0,5", "м2", "(5)", "1.", "А-1"])
def test_real_cell_tokens_are_kept(tok: str) -> None:
    from qurylys.document_processing.ocr.boxes import is_ruling_token

    assert not is_ruling_token(tok)


@pytest.fixture(autouse=True)
def _opt_in_ocr_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    """OCR tables are experimental and OFF by default; these tests opt in explicitly.
    A test that sets its own cap overrides this (monkeypatch.setenv runs later)."""
    monkeypatch.setenv("QURYLYS_OCR_TABLE_MAX_PAGES", "30")


def test_ocr_tables_are_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    from qurylys.document_processing.tables.extract import ocr_table_page_cap

    monkeypatch.delenv("QURYLYS_OCR_TABLE_MAX_PAGES", raising=False)
    assert ocr_table_page_cap() == 0
