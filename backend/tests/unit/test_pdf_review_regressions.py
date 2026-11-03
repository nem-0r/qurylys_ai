"""Regression tests for the Codex PDF review (findings #1, #2, #4, #20, #21)."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from qurylys.document_processing import pdf
from qurylys.document_processing.pipeline import PipelineStatus, run

SYN = Path(__file__).resolve().parents[3] / "datasets" / "synthetic"


def _pdf_with_ops(path: Path, repeats: int, pages: int = 1) -> Path:
    """PDF whose content stream repeats two text operators ``repeats`` times per page."""
    d = pymupdf.open()
    for _ in range(pages):
        page = d.new_page()
        page.insert_text((10, 10), "seed")
        xref = page.get_contents()[0]
        ops = (
            b"BT /helv 6 Tf 1 0 0 1 10 20 Tm (a) Tj ET\nBT /helv 6 Tf 1 0 0 1 30 40 Tm (b) Tj ET\n"
        )
        d.update_stream(xref, ops * repeats)
    d.save(path)
    return path


# --------------------------------------------------------------- #1 limits


def test_finding1_span_cap_per_page(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    f = _pdf_with_ops(tmp_path / "heavy.pdf", repeats=500)
    monkeypatch.setattr(pdf, "MAX_SPANS_PER_PAGE", 100)
    r = run(f)
    assert r.status is PipelineStatus.PARTIALLY_COMPLETED
    errs = [e for e in r.errors if e.error_type == "limit_exceeded"]
    assert errs and errs[0].page_no == 1 and errs[0].stage == "text_extraction"
    spans = sum(len(ln.spans) for b in r.pages[0].blocks for ln in b.lines)
    assert 0 < spans <= 100


def test_finding1_char_cap_per_document(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    f = _pdf_with_ops(tmp_path / "multi.pdf", repeats=50, pages=5)
    monkeypatch.setattr(pdf, "MAX_CHARS_PER_DOC", 120)
    r = run(f)
    assert r.status is PipelineStatus.PARTIALLY_COMPLETED
    assert any(e.error_type == "limit_exceeded" for e in r.errors)
    total = sum(len(b.text) for p in r.pages for b in p.blocks)
    assert total <= 120 + 200  # stops collecting, never unbounded
    assert len(r.pages) < 5


def test_finding1_wallclock_budget(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    f = _pdf_with_ops(tmp_path / "multi.pdf", repeats=5, pages=4)
    from qurylys.document_processing import pipeline

    monkeypatch.setattr(pipeline, "MAX_SECONDS_PER_DOC", -1.0)
    r = run(f)
    assert any(e.error_type == "limit_exceeded" for e in r.errors)
    assert r.status is PipelineStatus.PARTIALLY_COMPLETED


# --------------------------------------------------------------- #2 max_pages first


def test_finding2_max_pages_checked_before_page_work(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    d = pymupdf.open()
    for _ in range(30):
        d.new_page()
    f = tmp_path / "many.pdf"
    d.save(f)
    calls: list[int] = []
    real = pdf.inspect_page

    def spy(page: pymupdf.Page, page_no: int) -> pdf.PageInfo:
        calls.append(page_no)
        return real(page, page_no)

    monkeypatch.setattr(pdf, "inspect_page", spy)
    r = run(f, max_pages=1)
    assert calls == [1]
    assert any(e.error_type == "PageLimitExceeded" for e in r.errors)
    assert r.inspection is not None and r.inspection.page_count == 30
    assert len(r.pages) == 1


# --------------------------------------------------------------- #4 mupdf errors


def _bad_kids_pdf(tmp_path: Path) -> Path:
    d = pymupdf.open()
    d.new_page()
    f = tmp_path / "one.pdf"
    d.save(f)
    raw = f.read_bytes().replace(b"/Count 1/Kids[4 0 R]", b"/Count 2/Kids[4 0 R null]")
    assert b"null]" in raw
    out = tmp_path / "badkids.pdf"
    out.write_bytes(raw)
    return out


def test_finding4_mupdf_error_does_not_escape_pipeline(tmp_path: Path) -> None:
    r = run(_bad_kids_pdf(tmp_path))  # must not raise FzErrorFormat
    assert r.status in (PipelineStatus.PARTIALLY_COMPLETED, PipelineStatus.FAILED)
    assert r.errors


def test_finding4_load_page_maps_to_corrupt(tmp_path: Path) -> None:
    with pdf.open_pdf(_bad_kids_pdf(tmp_path)) as doc, pytest.raises(pdf.PdfCorruptError):
        pdf._load_page(doc, 2)


def test_finding4_bad_page_isolated_good_page_kept(tmp_path: Path) -> None:
    r = run(_bad_kids_pdf(tmp_path))
    assert r.inspection is not None
    assert [p.page_no for p in r.inspection.pages] == [1]
    assert any(e.page_no == 2 and e.stage == "inspect" for e in r.errors)
    assert r.status is PipelineStatus.PARTIALLY_COMPLETED


# --------------------------------------------------------------- #20 coverage coordinates


def _img_pdf(
    tmp_path: Path,
    mediabox: pymupdf.Rect,
    cropbox: pymupdf.Rect | None,
    img: pymupdf.Rect,
    rotation: int = 0,
) -> Path:
    pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 50, 50), False)
    pix.set_rect(pix.irect, (255,))
    d = pymupdf.open()
    p = d.new_page(width=mediabox.width, height=mediabox.height)
    if cropbox is not None:
        p.set_cropbox(cropbox)
    p.insert_image(img, pixmap=pix, keep_proportion=False)
    p.set_rotation(rotation)
    f = tmp_path / "img.pdf"
    d.save(f)
    return f


def test_finding20_cropbox_offset_scan_detected(tmp_path: Path) -> None:
    # visible area 600x800 at x 500..1100; image covers 75% of it.
    f = _img_pdf(
        tmp_path,
        pymupdf.Rect(0, 0, 1100, 800),
        pymupdf.Rect(500, 0, 1100, 800),
        pymupdf.Rect(500, 0, 950, 800),
    )
    assert pdf.inspect_pdf(f).pages[0].probable_scanned


def test_finding20_invisible_image_outside_cropbox(tmp_path: Path) -> None:
    f = _img_pdf(
        tmp_path,
        pymupdf.Rect(0, 0, 600, 600),
        pymupdf.Rect(0, 0, 100, 100),
        pymupdf.Rect(200, 200, 400, 400),
    )
    assert not pdf.inspect_pdf(f).pages[0].probable_scanned


def test_finding20_rotated_cropped_scan(tmp_path: Path) -> None:
    f = _img_pdf(
        tmp_path,
        pymupdf.Rect(0, 0, 1100, 800),
        pymupdf.Rect(500, 100, 1100, 700),
        pymupdf.Rect(500, 100, 1100, 700),
        rotation=90,
    )
    assert pdf.inspect_pdf(f).pages[0].probable_scanned


# --------------------------------------------------------------- #21 pixel cap


def test_finding21_integer_raster_dims_within_cap() -> None:
    eff = pdf.clamp_dpi(300, 5000, 5000)
    w, h = pdf.raster_size(5000, 5000, eff)
    assert w * h <= pdf.MAX_RENDER_PIXELS


def test_finding21_actual_pixmap_within_cap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pdf, "MAX_RENDER_PIXELS", 250_000)
    d = pymupdf.open()
    d.new_page(width=611.3, height=777.7)
    f = tmp_path / "p.pdf"
    d.save(f)
    pix = pymupdf.Pixmap(pdf.render_page(f, 1, 300))
    assert pix.width * pix.height <= 250_000


def test_finding20_mediabox_offset_scan_detected(tmp_path: Path) -> None:
    pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 50, 50), False)
    pix.set_rect(pix.irect, (255,))
    d = pymupdf.open()
    p = d.new_page(width=1100, height=800)
    p.set_mediabox(pymupdf.Rect(500, 0, 1100, 800))
    p.insert_image(pymupdf.Rect(500, 0, 950, 800), pixmap=pix, keep_proportion=False)
    f = tmp_path / "mb.pdf"
    d.save(f)
    info = pdf.inspect_pdf(f).pages[0]
    assert (info.width, info.height) == (600, 800)
    assert info.probable_scanned
