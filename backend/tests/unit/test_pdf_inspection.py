"""PDF inspection, safe opening, scanned detection, rendering and pipeline error handling."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest

from qurylys.document_processing import pdf
from qurylys.document_processing.pipeline import PipelineStatus, run

SYN = Path(__file__).resolve().parents[3] / "datasets" / "synthetic"


def test_inspect_text_pdf() -> None:
    insp = pdf.inspect_pdf(SYN / "contract_ru.pdf")
    assert insp.page_count == 1
    p = insp.pages[0]
    assert (p.width, p.height, p.rotation) == (595.0, 842.0, 0)
    assert p.has_text_layer and p.char_count > 200
    assert not p.probable_scanned


def test_inspect_rotated_reports_displayed_size() -> None:
    p = pdf.inspect_pdf(SYN / "contract_ru_rotated90.pdf").pages[0]
    assert (p.width, p.height, p.rotation) == (842.0, 595.0, 90)


def test_scanned_like_detected() -> None:
    p = pdf.inspect_pdf(SYN / "scanned_like.pdf").pages[0]
    assert p.probable_scanned
    assert not p.has_text_layer
    assert p.char_count == 0


def test_blank_page_is_not_scanned(tmp_path: Path) -> None:
    f = tmp_path / "blank.pdf"
    d = pymupdf.open()
    d.new_page()
    d.save(f)
    p = pdf.inspect_pdf(f).pages[0]
    assert not p.has_text_layer and not p.probable_scanned


def test_text_over_image_is_not_scanned(tmp_path: Path) -> None:
    """A full-page image with a real text layer on top (e.g. OCR'd scan) counts as text."""
    pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 50, 50), False)
    pix.set_rect(pix.irect, (255,))
    d = pymupdf.open()
    page = d.new_page()
    page.insert_image(page.rect, pixmap=pix)
    page.insert_text((50, 100), "This page has plenty of selectable text on it.")
    f = tmp_path / "ocr_layer.pdf"
    d.save(f)
    p = pdf.inspect_pdf(f).pages[0]
    assert p.has_text_layer and not p.probable_scanned


def test_empty_file_raises_empty() -> None:
    with pytest.raises(pdf.PdfEmptyError):
        pdf.inspect_pdf(SYN / "empty.pdf")


def test_zero_page_pdf_raises_empty_or_corrupt(tmp_path: Path) -> None:
    f = tmp_path / "zero_pages.pdf"
    f.write_bytes(
        b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\n"
        b"trailer<</Root 1 0 R/Size 3>>\n%%EOF\n"
    )
    with pytest.raises(pdf.PdfError) as exc:
        pdf.inspect_pdf(f)
    assert isinstance(exc.value, pdf.PdfEmptyError | pdf.PdfCorruptError)


def test_corrupt_raises_corrupt() -> None:
    with pytest.raises(pdf.PdfCorruptError):
        pdf.inspect_pdf(SYN / "corrupt.pdf")


def test_non_pdf_raises_corrupt(tmp_path: Path) -> None:
    f = tmp_path / "notes.pdf"
    f.write_text("just some text, not a pdf", encoding="utf-8")
    with pytest.raises(pdf.PdfCorruptError):
        pdf.inspect_pdf(f)


def test_encrypted_raises_encrypted(tmp_path: Path) -> None:
    f = tmp_path / "enc.pdf"
    d = pymupdf.open()
    d.new_page().insert_text((50, 50), "secret")
    d.save(f, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="owner")
    with pytest.raises(pdf.PdfEncryptedError):
        pdf.inspect_pdf(f)
    with pytest.raises(pdf.PdfEncryptedError):
        pdf.extract_text_blocks(f, 1)
    with pytest.raises(pdf.PdfEncryptedError):
        pdf.render_page(f, 1, 72)


def test_missing_file_is_not_swallowed(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        pdf.inspect_pdf(tmp_path / "nope.pdf")


def test_page_out_of_range() -> None:
    with pytest.raises(pdf.PageNotFoundError):
        pdf.extract_text_blocks(SYN / "contract_ru.pdf", 2)
    with pytest.raises(pdf.PageNotFoundError):
        pdf.extract_text_blocks(SYN / "contract_ru.pdf", 0)


def test_block_line_span_ids_and_text() -> None:
    blocks = pdf.extract_text_blocks(SYN / "contract_kk.pdf", 1)
    assert blocks
    ids = [b.block_id for b in blocks]
    assert len(ids) == len(set(ids))
    text = "\n".join(b.text for b in blocks)
    assert "Құрылыс" in text and "Мердігер" in text
    b = blocks[0]
    assert b.lines[0].line_id.startswith(b.block_id)
    assert b.lines[0].spans[0].span_id.startswith(b.lines[0].line_id)


def test_kazakh_glyph_roundtrip() -> None:
    text = " ".join(b.text for b in pdf.extract_text_blocks(SYN / "contract_kk.pdf", 1))
    for word in ("ЖҰМЫС", "ШАРТЫ", "Тапсырыс", "құны", "теңге", "жұмыстарын", "міндеттенеді"):
        assert word in text


def test_render_png_and_dpi_cap(tmp_path: Path) -> None:
    f = SYN / "contract_ru.pdf"
    png = pdf.render_page(f, 1, 72)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    pix = pymupdf.Pixmap(png)
    assert (pix.width, pix.height) == (595, 842)
    big = pymupdf.Pixmap(pdf.render_page(f, 1, 10_000))
    assert abs(big.width - 595 * pdf.MAX_DPI / 72) <= 1
    assert pdf.clamp_dpi(10_000, 595, 842) == pdf.MAX_DPI
    assert pdf.clamp_dpi(1, 595, 842) == pdf.MIN_DPI
    with pytest.raises(ValueError):
        pdf.clamp_dpi(0, 595, 842)


def test_clamp_dpi_limits_pixels_on_huge_pages() -> None:
    eff = pdf.clamp_dpi(300, 5000, 5000)
    px = (5000 * eff / 72) ** 2
    assert px <= pdf.MAX_RENDER_PIXELS * 1.001


def test_bbox_points_pixels_roundtrip() -> None:
    bbox = (10.0, 20.0, 110.0, 70.5)
    px = pdf.bbox_points_to_pixels(bbox, 144)
    assert px == (20.0, 40.0, 220.0, 141.0)
    assert pdf.bbox_pixels_to_points(px, 144) == pytest.approx(bbox)


# ---------------------------------------------------------------- pipeline


@pytest.mark.parametrize(
    ("name", "error"),
    [
        ("empty", "PdfEmptyError"),
        ("corrupt", "PdfCorruptError"),
        ("encrypted", "PdfEncryptedError"),
    ],
)
def test_pipeline_bad_files_fail_without_raising(name: str, error: str) -> None:
    r = run(SYN / f"{name}.pdf")
    assert r.status is PipelineStatus.FAILED
    assert r.errors[0].stage == "inspect" and r.errors[0].error_type == error
    assert "inspect" in r.timings_ms and r.fields == []
    assert json.loads(r.model_dump_json())["status"] == "failed"


def test_pipeline_ok_has_timings_and_serializes() -> None:
    r = run(SYN / "contract_ru.pdf")
    assert r.status is PipelineStatus.COMPLETED
    assert set(r.timings_ms) == {"inspect", "text_extraction", "rules"}
    assert all(v >= 0 for v in r.timings_ms.values())
    assert len(r.fields) == 7
    assert json.loads(r.model_dump_json())["fields"][0]["method"] == "rule"


def test_pipeline_scanned_flags_ocr_candidate() -> None:
    r = run(SYN / "scanned_like.pdf", enable_ocr=False)
    assert r.ocr_candidate_pages == [1]
    assert all(f.status.value == "not_found" for f in r.fields)


def test_pipeline_page_error_keeps_partial_results(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    real = pdf.extract_blocks_from_page

    def boom(page: pymupdf.Page, page_no: int) -> list[pdf.TextBlock]:
        if page_no == 2:
            raise RuntimeError("boom")
        return real(page, page_no)

    monkeypatch.setattr(pdf, "extract_blocks_from_page", boom)
    f = SYN / "contract_ru.pdf"
    # build a two-page copy to hit the failing page
    two = pymupdf.open(f)
    two.insert_pdf(pymupdf.open(f))
    out = tmp_path / "two.pdf"
    two.save(out)
    r = run(out)
    assert r.status is PipelineStatus.PARTIALLY_COMPLETED
    assert [e.page_no for e in r.errors] == [2]
    assert len(r.pages) == 1
    found = {x.field_name: x.status.value for x in r.fields}
    assert found["contract_number"] == "found"
