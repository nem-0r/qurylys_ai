"""Opt-in bounded PDF-region rasterization for local vision diagnostics.

Coordinates follow pdf.py: displayed PDF points, rotation applied. The returned source
region describes input coverage, never model evidence. No model or network is invoked.
Native MuPDF parsing is in-process, so these raster limits are not a native CPU/RSS sandbox.
"""

# mypy: disable-error-code="no-untyped-call"
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from qurylys.document_processing.pdf import BBox, PdfLimitError, _load_page, open_pdf

RENDER_VERSION = "vision-region-1.0.0"
MAX_SIDE = 2048
MAX_PIXELS = 4_000_000
MAX_PNG_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True)
class RenderedVisionRegion:
    png: bytes = field(repr=False)
    page_no: int
    bbox: BBox
    width: int
    height: int
    render_version: str = RENDER_VERSION


def render_vision_region(
    path: str | Path,
    page_no: int,
    *,
    bbox: BBox | None = None,
    dpi: float = 120,
) -> RenderedVisionRegion:
    """Render one explicit region (or full page), refusing invalid/outside coordinates.

    Large pages are downscaled before raster allocation. Outputs are RGB PNG with no alpha;
    no files are written, and original PDF bytes are untouched.
    """
    if isinstance(page_no, bool) or not isinstance(page_no, int) or page_no < 1:
        raise ValueError("page_no must be a positive integer")
    if isinstance(dpi, bool) or not math.isfinite(dpi) or not 36 <= dpi <= 150:
        raise ValueError("vision dpi must be finite in 36..150")
    with open_pdf(path) as doc:
        page = _load_page(doc, page_no)
        rect = page.rect
        coords = bbox if bbox is not None else tuple(rect)
        if len(coords) != 4 or not all(math.isfinite(v) for v in coords):
            raise ValueError("vision bbox must contain four finite coordinates")
        x0, y0, x1, y1 = coords
        if x0 < rect.x0 or y0 < rect.y0 or x1 > rect.x1 or y1 > rect.y1 or x1 <= x0 or y1 <= y0:
            raise ValueError("vision bbox must be inside the displayed page")
        w, h = x1 - x0, y1 - y0
        if min(w, h) < 1:
            raise ValueError("vision region dimensions must be at least one PDF point")
        zoom = min(dpi / 72, MAX_SIDE / w, MAX_SIDE / h, (MAX_PIXELS / (w * h)) ** 0.5)
        if min(w * zoom, h * zoom) < 1:
            raise PdfLimitError("vision region is too thin at the bounded raster scale")
        # MuPDF rounds the absolute scaled clip endpoints outward, including fractional
        # origins. Account for that BEFORE native raster allocation.
        for _ in range(64):
            pw = math.ceil(x1 * zoom) - math.floor(x0 * zoom)
            ph = math.ceil(y1 * zoom) - math.floor(y0 * zoom)
            if max(pw, ph) <= MAX_SIDE and pw * ph <= MAX_PIXELS:
                break
            zoom *= 0.999
        else:
            raise PdfLimitError("vision raster bounds could not be satisfied")
        pix = page.get_pixmap(
            matrix=pymupdf.Matrix(zoom, zoom),
            clip=pymupdf.Rect(coords),
            colorspace=pymupdf.csRGB,
            alpha=False,
        )
        if (
            min(pix.width, pix.height) < 1
            or max(pix.width, pix.height) > MAX_SIDE
            or pix.width * pix.height > MAX_PIXELS
        ):
            raise PdfLimitError("vision raster limit exceeded")
        png = bytes(pix.tobytes("png"))
        if len(png) > MAX_PNG_BYTES:
            raise PdfLimitError("vision PNG byte limit exceeded")
        return RenderedVisionRegion(png, page_no, (x0, y0, x1, y1), pix.width, pix.height)
