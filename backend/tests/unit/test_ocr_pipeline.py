"""OCR stage in the pipeline with fake engines: mapping, method tagging, error contracts."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pymupdf
import pytest

from qurylys.document_processing import pdf
from qurylys.document_processing.ocr.base import (
    OcrFailedError,
    OcrLine,
    OcrPage,
    OcrUnavailableError,
    OcrWord,
)
from qurylys.document_processing.ocr.convert import ocr_page_to_blocks
from qurylys.document_processing.ocr.preprocess import Deskew, decode_gray
from qurylys.document_processing.ocr.tesseract import TesseractCli
from qurylys.document_processing.pipeline import PipelineStatus, run
from qurylys.extraction.models import FieldStatus

SYN = Path(__file__).resolve().parents[3] / "datasets" / "synthetic"
DPI = 300


def words_line(text: str, x0: float, y0: float, block: int = 1, line: int = 1) -> OcrLine:
    """Line of words, 10 px per char, 30 px high, 10 px gaps (pixel coordinates)."""
    words: list[OcrWord] = []
    x = x0
    for tok in text.split():
        w = 10.0 * len(tok)
        words.append(OcrWord(text=tok, confidence=90.0, bbox=(x, y0, x + w, y0 + 30.0),
                             block_no=block, line_no=line))  # fmt: skip
        x += w + 10.0
    return OcrLine(text=text, confidence=90.0, bbox=(x0, y0, x - 10.0, y0 + 30.0),
                   words=words, block_no=block)  # fmt: skip


def page_of(lines: list[OcrLine], w: int = 2480, h: int = 3508) -> OcrPage:
    return OcrPage(width_px=w, height_px=h, engine="fake", languages=["ru"],
                   words=[x for ln in lines for x in ln.words], lines=lines)  # fmt: skip


class FakeEngine:
    name = "fake"

    def __init__(self, lines: list[OcrLine] | None = None) -> None:
        self.lines = lines or []
        self.seen_sizes: list[tuple[int, int]] = []
        self.calls = 0

    def recognize(self, image_png: bytes, langs: Sequence[str]) -> OcrPage:
        self.calls += 1
        g = decode_gray(image_png)
        self.seen_sizes.append((g.shape[1], g.shape[0]))
        return page_of(self.lines, g.shape[1], g.shape[0])


def scan_pdf(path: Path, pages: int = 1, rotation: int = 0) -> Path:
    doc = pymupdf.open()
    png = pymupdf.Pixmap(pymupdf.csGRAY, 40, 40, bytes([255]) * 1600, False).tobytes("png")
    for _ in range(pages):
        page = doc.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=png)
        if rotation:
            page.set_rotation(rotation)
    doc.save(path)
    doc.close()
    return path


# ------------------------------------------------------------------ pixel -> point mapping


def test_pixels_to_points_scale_and_word_spans() -> None:
    page = page_of([words_line("ДОГОВОР № 15/СМР-2025", 300, 600)])
    (block,) = ocr_page_to_blocks(page, 1, DPI)
    (line,) = block.lines
    assert line.text == "ДОГОВОР № 15/СМР-2025"  # words re-joined with single spaces
    first = line.spans[0]
    assert first.text == "ДОГОВОР "  # trailing space so PageText offsets stay aligned
    assert line.spans[-1].text == "15/СМР-2025"
    # 300 px @ 300 dpi = 72 pt; 600 px = 144 pt; word is 70 px wide = 16.8 pt, 30 px = 7.2 pt
    assert first.bbox == pytest.approx((72.0, 144.0, 88.8, 151.2), abs=0.01)
    assert block.bbox[0] == line.bbox[0] == 72.0


def test_deskew_is_undone_before_scaling() -> None:
    page = page_of([words_line("AAAA", 1000, 1000)])
    dk = Deskew(angle_deg=0.0, width=2480, height=3508)
    (b0,) = ocr_page_to_blocks(page, 1, DPI, None)
    (b1,) = ocr_page_to_blocks(page, 1, DPI, dk)
    assert b0.bbox == b1.bbox  # zero angle is the identity
    dk2 = Deskew(angle_deg=2.0, width=2480, height=3508)
    (b2,) = ocr_page_to_blocks(page, 1, DPI, dk2)
    assert b2.bbox != b0.bbox


def test_rotated_page_pixels_map_to_displayed_points(tmp_path: Path) -> None:
    """Page with /Rotate 90 is rendered displayed-side-up (842x595 pt); a word at pixel
    (x, y) maps to displayed point (x*72/dpi, y*72/dpi) with a top-left origin."""
    path = scan_pdf(tmp_path / "rot.pdf", rotation=90)
    eng = FakeEngine([words_line("№ 15/СМР-2025", 150, 300)])
    r = run(path, ocr_engine=eng, ocr_dpi=150)
    assert eng.seen_sizes[0][0] > eng.seen_sizes[0][1]  # landscape bitmap
    assert eng.seen_sizes[0] == pdf.raster_size(842, 595, 150)
    assert r.inspection is not None and r.inspection.pages[0].rotation == 90
    num = next(f for f in r.fields if f.field_name == "contract_number")
    # "№ 15/СМР-2025" rule needs a contract word; assert block geometry instead
    block = r.pages[0].blocks[0]
    scale = 72 / 150
    assert block.lines[0].spans[0].bbox == pytest.approx(
        (150 * scale, 300 * scale, (150 + 10) * scale, 330 * scale), abs=0.01
    )
    assert num.status is FieldStatus.NOT_FOUND  # no 'договор' word -> rule correctly refuses


def test_rotated_text_layer_bbox_matches_rendered_pixels() -> None:
    """Ground truth for the displayed-space contract: the text-layer bbox of the title on the
    /Rotate 90 fixture, converted to pixels, must sit on dark (ink) pixels of the render."""
    path = SYN / "contract_ru_rotated90.pdf"
    blocks = pdf.extract_text_blocks(path, 1)
    bbox = blocks[0].lines[0].bbox
    png = pdf.render_page(path, 1, DPI)
    g = decode_gray(png)
    x0, y0, x1, y1 = (int(v) for v in pdf.bbox_points_to_pixels(bbox, DPI))
    crop = g[y0:y1, x0:x1]
    assert crop.size and (crop < 128).mean() > 0.03
    # the point-mirrored region (wrong orientation) must be mostly empty
    h, w = g.shape
    mirror = g[h - y1 : h - y0, w - x1 : w - x0]
    assert (mirror < 128).mean() < (crop < 128).mean() / 2
    assert isinstance(g, np.ndarray)


# ------------------------------------------------------------------ pipeline behaviour


def test_ocr_fields_are_tagged_ocr_with_rule_id_kept(tmp_path: Path) -> None:
    path = scan_pdf(tmp_path / "s.pdf")
    eng = FakeEngine([
        words_line("ДОГОВОР ПОДРЯДА № 15/СМР-2025", 300, 600, line=1),
        words_line("ТОО «Демо Строй», именуемое в дальнейшем «Заказчик»", 300, 700, line=2),
    ])  # fmt: skip
    r = run(path, ocr_engine=eng)
    assert r.status is PipelineStatus.COMPLETED
    assert r.ocr_pages == [1] and r.ocr_engine == "fake"
    assert "ocr" in r.timings_ms and r.ocr_page_ms[1] >= 0
    assert r.ocr_mean_confidence == {1: 90.0}
    num = next(f for f in r.fields if f.field_name == "contract_number")
    assert num.status is FieldStatus.FOUND and num.normalized_value == "15/СМР-2025"
    assert num.method == "ocr" and num.rule_id
    assert num.evidence is not None and num.evidence.source == "ocr"
    assert num.evidence.text_span == "15/СМР-2025"
    assert num.evidence.bbox[0] > 72 and num.evidence.bbox[1] == pytest.approx(144.0, abs=0.01)
    notfound = next(f for f in r.fields if f.field_name == "total_amount")
    assert notfound.status is FieldStatus.NOT_FOUND and notfound.method == "rule"
    assert r.pages[0].blocks  # blocks replaced by OCR blocks


def test_text_pdf_never_triggers_ocr() -> None:
    eng = FakeEngine()
    r = run(SYN / "contract_ru.pdf", ocr_engine=eng)
    assert eng.calls == 0 and "ocr" not in r.timings_ms and r.ocr_pages == []
    assert all(f.method == "rule" for f in r.fields)
    assert set(r.timings_ms) == {"inspect", "text_extraction", "rules"}


def test_enable_ocr_false_skips_stage(tmp_path: Path) -> None:
    eng = FakeEngine()
    r = run(scan_pdf(tmp_path / "s.pdf"), enable_ocr=False, ocr_engine=eng)
    assert eng.calls == 0 and "ocr" not in r.timings_ms
    assert r.ocr_candidate_pages == [1]


def test_force_ocr_runs_on_text_pages() -> None:
    eng = FakeEngine()
    r = run(SYN / "contract_ru.pdf", ocr_engine=eng, force_ocr=True)
    assert eng.calls >= 1 and r.ocr_pages == [1]


def test_missing_binary_is_stage_error_not_crash(tmp_path: Path) -> None:
    eng = TesseractCli(binary="definitely-not-a-tesseract-binary")
    r = run(scan_pdf(tmp_path / "s.pdf", pages=2), ocr_engine=eng)
    assert r.status is PipelineStatus.PARTIALLY_COMPLETED
    ocr_errors = [e for e in r.errors if e.stage == "ocr"]
    assert [e.error_type for e in ocr_errors] == ["ocr_unavailable"]  # once, then aborted
    assert len(r.fields) == 7 and all(f.status is FieldStatus.NOT_FOUND for f in r.fields)
    assert r.inspection is not None and "ocr" in r.timings_ms


class FlakyEngine(FakeEngine):
    def recognize(self, image_png: bytes, langs: Sequence[str]) -> OcrPage:
        self.calls += 1
        if self.calls <= 3:  # every preprocessing variant of page 1 fails
            raise OcrFailedError("tesseract exit 1: boom")
        return page_of([words_line("ДОГОВОР № 7-2025", 300, 600)])


def test_page_failure_keeps_other_pages(tmp_path: Path) -> None:
    r = run(scan_pdf(tmp_path / "s.pdf", pages=2), ocr_engine=FlakyEngine())
    assert r.status is PipelineStatus.PARTIALLY_COMPLETED
    (err,) = [e for e in r.errors if e.stage == "ocr"]
    assert (err.page_no, err.error_type) == (1, "ocr_failed")
    assert r.ocr_pages == [2]
    num = next(f for f in r.fields if f.field_name == "contract_number")
    assert num.status is FieldStatus.FOUND and num.evidence is not None
    assert num.evidence.page_no == 2 and num.method == "ocr"


class BrokenEngine(FakeEngine):
    def recognize(self, image_png: bytes, langs: Sequence[str]) -> OcrPage:
        raise RuntimeError("unexpected")


def test_unexpected_engine_exception_is_isolated(tmp_path: Path) -> None:
    r = run(scan_pdf(tmp_path / "s.pdf"), ocr_engine=BrokenEngine())
    assert [(e.stage, e.error_type) for e in r.errors] == [("ocr", "RuntimeError")]
    assert r.status is PipelineStatus.PARTIALLY_COMPLETED


class UnavailableEngine(FakeEngine):
    def recognize(self, image_png: bytes, langs: Sequence[str]) -> OcrPage:
        raise OcrUnavailableError("no engine")


def test_unavailable_custom_engine(tmp_path: Path) -> None:
    r = run(scan_pdf(tmp_path / "s.pdf"), ocr_engine=UnavailableEngine())
    assert [e.error_type for e in r.errors] == ["ocr_unavailable"]


def test_run_signature_backward_compatible() -> None:
    r = run(SYN / "contract_ru.pdf", 10)
    assert r.status is PipelineStatus.COMPLETED
