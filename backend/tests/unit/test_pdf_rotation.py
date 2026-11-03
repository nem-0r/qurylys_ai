"""Bbox correctness for /Rotate 0/90/180/270: displayed top-left-origin points."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from qurylys.document_processing import pdf

W, H = 595.0, 842.0
TEXT = "ROTATION PROBE 123456"


def _make(path: Path, rotation: int) -> None:
    d = pymupdf.open()
    page = d.new_page(width=W, height=H)
    page.insert_text((100, 200), TEXT, fontsize=20)
    page.set_rotation(rotation)
    d.save(path)


def _expected(rect: tuple[float, float, float, float], rotation: int) -> tuple[float, ...]:
    """Independent derivation: map an unrotated top-left rect to the displayed page."""
    x0, y0, x1, y1 = rect
    pts = {
        0: lambda x, y: (x, y),
        90: lambda x, y: (H - y, x),
        180: lambda x, y: (W - x, H - y),
        270: lambda x, y: (y, W - x),
    }[rotation]
    a, b = pts(x0, y0), pts(x1, y1)
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_bbox_matches_independent_transform(tmp_path: Path, rotation: int) -> None:
    base = tmp_path / "r0.pdf"
    _make(base, 0)
    rot = tmp_path / f"r{rotation}.pdf"
    _make(rot, rotation)

    base_bbox = pdf.extract_text_blocks(base, 1)[0].bbox
    got = pdf.extract_text_blocks(rot, 1)[0].bbox
    assert got == pytest.approx(_expected(base_bbox, rotation), abs=0.02)

    info = pdf.inspect_pdf(rot).pages[0]
    assert info.rotation == rotation
    assert (info.width, info.height) == ((W, H) if rotation in (0, 180) else (H, W))
    # bbox lies inside the displayed page
    assert 0 <= got[0] < got[2] <= info.width and 0 <= got[1] < got[3] <= info.height


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_bbox_covers_the_ink_in_the_rendered_page(tmp_path: Path, rotation: int) -> None:
    """Render at 72 dpi (1 px == 1 pt) and check the dark pixels sit inside the bbox."""
    f = tmp_path / "r.pdf"
    _make(f, rotation)
    x0, y0, x1, y1 = pdf.extract_text_blocks(f, 1)[0].bbox
    pix = pymupdf.Pixmap(pdf.render_page(f, 1, 72))
    assert (pix.width, pix.height) == ((595, 842) if rotation in (0, 180) else (842, 595))
    dark_in = dark_out = 0
    for y in range(pix.height):
        for x in range(pix.width):
            if sum(pix.pixel(x, y)[:3]) < 300:
                if x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1:
                    dark_in += 1
                else:
                    dark_out += 1
    assert dark_in > 100
    assert dark_out == 0


def test_rotated_synthetic_matches_upright_transform() -> None:
    syn = Path(__file__).resolve().parents[3] / "datasets" / "synthetic"
    up = pdf.extract_text_blocks(syn / "contract_ru.pdf", 1)
    rot = pdf.extract_text_blocks(syn / "contract_ru_rotated90.pdf", 1)
    assert len(up) == len(rot)
    for a, b in zip(up, rot, strict=True):
        assert b.bbox == pytest.approx(_expected(a.bbox, 90), abs=0.02)
