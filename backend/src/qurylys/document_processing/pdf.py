"""Safe, page-by-page PDF access built on PyMuPDF.

Coordinate contract (docs/DATA_MODEL.md): every bbox is ``[x0, y0, x1, y1]`` in PDF points
(1/72 inch), origin at the top-left of the page *as displayed*, i.e. with /Rotate applied.
``PageInfo.width/height`` are expressed in the same displayed space.

PyMuPDF reports text coordinates in the *unrotated* page space; we convert them with
``page.rotation_matrix`` so that rotated pages produce displayed-space boxes.
"""

# mypy: disable-error-code="no-untyped-call,no-any-return"
from __future__ import annotations

import math
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pymupdf
from pydantic import BaseModel, ConfigDict, Field

pymupdf.TOOLS.mupdf_display_errors(False)

PDF_POINTS_PER_INCH = 72.0
MIN_DPI = 36
MAX_DPI = 300
MAX_RENDER_PIXELS = 40_000_000
DEFAULT_RENDER_DPI = 150

# Content-complexity limits (finding #1). Exceeding one stops collection and is reported as a
# typed ``limit_exceeded`` error with the partial result kept; never silent.
# Future hardening: run parsing in an isolated child process with memory/CPU rlimits; the
# in-process caps below cannot bound memory used by MuPDF itself while it builds a page.
MAX_SPANS_PER_PAGE = 20_000
MAX_CHARS_PER_DOC = 2_000_000

# Scanned-page heuristic thresholds (see ``_is_probably_scanned``).
MIN_TEXT_CHARS = 20
MIN_IMAGE_COVERAGE = 0.5

BBox = tuple[float, float, float, float]


class PdfError(Exception):
    """Base class for PDF access errors."""


class PdfCorruptError(PdfError):
    """File is not a readable PDF."""


class PdfEncryptedError(PdfError):
    """PDF requires a password."""


class PdfEmptyError(PdfError):
    """File is zero bytes or the PDF has no pages."""


class PageNotFoundError(PdfError, IndexError):
    """Requested page_no is outside 1..page_count."""


class PdfLimitError(PdfError):
    """A content-complexity limit was hit. ``partial`` holds what was collected before it."""

    error_type = "limit_exceeded"

    def __init__(self, message: str, partial: list[TextBlock] | None = None) -> None:
        super().__init__(message)
        self.partial: list[TextBlock] = partial or []


# MuPDF raises its own exception family (``FzErrorBase``) that is not a RuntimeError.
_MUPDF_ERRORS: tuple[type[BaseException], ...] = (
    pymupdf.mupdf.FzErrorBase,
    RuntimeError,
    ValueError,
)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class PageInfo(_Frozen):
    page_no: int = Field(ge=1, description="1-based page number")
    width: float = Field(gt=0, description="Displayed width in points (rotation applied)")
    height: float = Field(gt=0, description="Displayed height in points (rotation applied)")
    rotation: int = Field(description="/Rotate value: 0, 90, 180 or 270")
    has_text_layer: bool
    char_count: int = Field(ge=0, description="Non-whitespace characters in the text layer")
    probable_scanned: bool


class PageIssue(_Frozen):
    """A page that could not be inspected (isolated; other pages are still reported)."""

    page_no: int
    error_type: str
    message: str


class PdfInspection(_Frozen):
    page_count: int = Field(description="Real number of pages in the document")
    pages: list[PageInfo]
    page_issues: list[PageIssue] = Field(default_factory=list)
    truncated: bool = Field(default=False, description="Stopped early (max_pages / time budget)")

    @property
    def any_scanned(self) -> bool:
        return any(p.probable_scanned for p in self.pages)


class TextSpan(_Frozen):
    span_id: str
    text: str
    bbox: BBox
    font: str = ""
    size: float = 0.0


class TextLine(_Frozen):
    line_id: str
    text: str
    bbox: BBox
    spans: list[TextSpan]


class TextBlock(_Frozen):
    block_id: str
    page_no: int
    text: str
    bbox: BBox
    lines: list[TextLine]


# --------------------------------------------------------------------------- opening


def _check_magic(path: Path) -> None:
    with path.open("rb") as fh:
        head = fh.read(1024)
    if not head:
        raise PdfEmptyError(f"file is empty: {path.name}")
    if b"%PDF-" not in head:
        raise PdfCorruptError(f"missing %PDF header: {path.name}")


@contextmanager
def open_pdf(path: str | Path) -> Iterator[pymupdf.Document]:
    """Open a PDF, mapping failures to typed errors. Always closes the document."""
    p = Path(path)
    _check_magic(p)  # FileNotFoundError propagates untouched
    try:
        doc = pymupdf.open(p)
    except pymupdf.EmptyFileError as exc:
        raise PdfEmptyError(str(exc)) from exc
    except _MUPDF_ERRORS as exc:
        raise PdfCorruptError(str(exc)) from exc
    try:
        if doc.needs_pass:
            raise PdfEncryptedError(f"PDF is password protected: {p.name}")
        if not doc.is_pdf:
            raise PdfCorruptError(f"not a PDF document: {p.name}")
        try:
            page_count = doc.page_count
        except _MUPDF_ERRORS as exc:
            raise PdfCorruptError(str(exc)) from exc
        if page_count == 0:
            raise PdfEmptyError(f"PDF has no pages: {p.name}")
        yield doc
    finally:
        doc.close()


def _load_page(doc: pymupdf.Document, page_no: int) -> pymupdf.Page:
    if page_no < 1 or page_no > doc.page_count:
        raise PageNotFoundError(f"page {page_no} not in 1..{doc.page_count}")
    try:
        return doc.load_page(page_no - 1)
    except _MUPDF_ERRORS as exc:
        raise PdfCorruptError(f"cannot load page {page_no}: {exc}") from exc


# --------------------------------------------------------------------------- inspection


def _image_coverage(page: pymupdf.Page) -> float:
    """Fraction (0..1) of the *visible* page area covered by images.

    ``get_image_info`` bboxes live in the unrotated, mediabox-anchored y-down space, which is
    the space ``page.cropbox`` is reported in. Both sides are therefore intersected in that
    one system (rotation does not change areas). Overlaps are summed, then capped.
    """
    visible = pymupdf.Rect(page.cropbox)
    area = visible.width * visible.height
    if area <= 0:
        return 0.0
    covered = 0.0
    for info in page.get_image_info():
        r = pymupdf.Rect(info["bbox"]) & visible
        if not r.is_empty:
            covered += r.width * r.height
    return min(1.0, covered / area)


def _is_probably_scanned(char_count: int, image_coverage: float) -> bool:
    """Heuristic: a page is probably a scan when it has (almost) no text layer
    (< ``MIN_TEXT_CHARS`` non-whitespace characters) AND images cover at least
    ``MIN_IMAGE_COVERAGE`` of the page. A blank page without images is *not* scanned.
    Limitation: scans that already carry an OCR text layer are reported as text pages.
    """
    return char_count < MIN_TEXT_CHARS and image_coverage >= MIN_IMAGE_COVERAGE


def inspect_page(page: pymupdf.Page, page_no: int) -> PageInfo:
    text = page.get_text("text")
    char_count = sum(1 for ch in text if not ch.isspace())
    rect = page.rect  # displayed orientation
    return PageInfo(
        page_no=page_no,
        width=round(rect.width, 2),
        height=round(rect.height, 2),
        rotation=page.rotation,
        has_text_layer=char_count > 0,
        char_count=char_count,
        probable_scanned=_is_probably_scanned(char_count, _image_coverage(page)),
    )


def inspect_pdf(
    path: str | Path, max_pages: int | None = None, deadline: float | None = None
) -> PdfInspection:
    """Per-page geometry and text-layer facts. Pages are visited one at a time.

    ``max_pages`` is applied from ``doc.page_count`` *before* any per-page work. ``deadline``
    is an absolute ``time.monotonic()`` value checked between pages. A page whose inspection
    fails is recorded in ``page_issues`` and the remaining pages are still inspected.
    """
    with open_pdf(path) as doc:
        total = doc.page_count
        last = total if max_pages is None else min(total, max(0, max_pages))
        pages: list[PageInfo] = []
        issues: list[PageIssue] = []
        truncated = last < total
        for n in range(1, last + 1):
            if deadline is not None and time.monotonic() > deadline:
                truncated = True
                break
            try:
                pages.append(inspect_page(_load_page(doc, n), n))
            except PdfError as exc:
                issues.append(PageIssue(page_no=n, error_type=type(exc).__name__,
                                        message=str(exc)))  # fmt: skip
            except _MUPDF_ERRORS as exc:
                issues.append(PageIssue(page_no=n, error_type="PdfCorruptError",
                                        message=str(exc)))  # fmt: skip
    return PdfInspection(page_count=total, pages=pages, page_issues=issues, truncated=truncated)


# --------------------------------------------------------------------------- text


def to_displayed_bbox(raw: Any, page: pymupdf.Page) -> BBox:
    """Map an unrotated-page-space rect to displayed top-left-origin points."""
    r = pymupdf.Rect(raw) * page.rotation_matrix
    r.normalize()
    return (round(r.x0, 2), round(r.y0, 2), round(r.x1, 2), round(r.y1, 2))


def extract_blocks_from_page(
    page: pymupdf.Page, page_no: int, max_spans: int | None = None
) -> list[TextBlock]:
    """Text blocks of a page. Stops after ``max_spans`` spans (default ``MAX_SPANS_PER_PAGE``)
    and raises ``PdfLimitError`` carrying the blocks collected so far."""
    limit = MAX_SPANS_PER_PAGE if max_spans is None else max_spans
    data = page.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)
    blocks: list[TextBlock] = []
    n_spans = 0
    exceeded = False
    for b_idx, block in enumerate(data.get("blocks", [])):
        if block.get("type") != 0:  # text blocks only
            continue
        block_id = f"p{page_no}-b{b_idx}"
        lines: list[TextLine] = []
        for l_idx, line in enumerate(block.get("lines", [])):
            line_id = f"{block_id}-l{l_idx}"
            spans: list[TextSpan] = []
            for s_idx, span in enumerate(line.get("spans", [])):
                if not span["text"]:
                    continue
                if n_spans >= limit:
                    exceeded = True
                    break
                n_spans += 1
                spans.append(
                    TextSpan(
                        span_id=f"{line_id}-s{s_idx}",
                        text=span["text"],
                        bbox=to_displayed_bbox(span["bbox"], page),
                        font=span.get("font", ""),
                        size=round(float(span.get("size", 0.0)), 2),
                    )
                )
            if exceeded and not spans:
                break
            if not spans:
                continue
            lines.append(
                TextLine(
                    line_id=line_id,
                    text="".join(s.text for s in spans),
                    bbox=to_displayed_bbox(line["bbox"], page),
                    spans=spans,
                )
            )
        if lines:
            blocks.append(
                TextBlock(
                    block_id=block_id,
                    page_no=page_no,
                    text="\n".join(ln.text for ln in lines),
                    bbox=to_displayed_bbox(block["bbox"], page),
                    lines=lines,
                )
            )
        if exceeded:
            raise PdfLimitError(
                f"page {page_no}: more than {limit} text spans; extraction stopped", blocks
            )
    return blocks


def extract_text_blocks(path: str | Path, page_no: int) -> list[TextBlock]:
    """Text blocks of one page (1-based) with displayed-space bboxes."""
    with open_pdf(path) as doc:
        return extract_blocks_from_page(_load_page(doc, page_no), page_no)


# --------------------------------------------------------------------------- rendering


def raster_size(width_pt: float, height_pt: float, dpi: float) -> tuple[int, int]:
    """Integer bitmap size (pixels) produced for a page of the given size at ``dpi``."""
    scale = dpi / PDF_POINTS_PER_INCH
    return max(1, math.ceil(width_pt * scale)), max(1, math.ceil(height_pt * scale))


def clamp_dpi(dpi: float, width_pt: float, height_pt: float) -> float:
    """Cap dpi to [MIN_DPI, MAX_DPI] and so that the *integer* bitmap stays within
    ``MAX_RENDER_PIXELS`` (checked on the final rounded dimensions)."""
    if dpi <= 0:
        raise ValueError("dpi must be positive")
    eff = min(max(float(dpi), MIN_DPI), MAX_DPI)
    w, h = raster_size(width_pt, height_pt, eff)
    if w * h > MAX_RENDER_PIXELS:
        eff = eff * (MAX_RENDER_PIXELS / (w * h)) ** 0.5
        for _ in range(64):  # rounding up can still overshoot by a hair; shrink until it fits
            w, h = raster_size(width_pt, height_pt, eff)
            if w * h <= MAX_RENDER_PIXELS:
                break
            eff *= 0.999
    return eff


def render_page(path: str | Path, page_no: int, dpi: float = DEFAULT_RENDER_DPI) -> bytes:
    """Render one page (displayed orientation) to PNG bytes. Use ``clamp_dpi`` with the page
    size to learn the effective dpi for bbox conversion."""
    with open_pdf(path) as doc:
        page = _load_page(doc, page_no)
        eff = clamp_dpi(dpi, page.rect.width, page.rect.height)
        zoom = eff / PDF_POINTS_PER_INCH
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return bytes(pix.tobytes("png"))


def bbox_points_to_pixels(bbox: BBox, dpi: float) -> BBox:
    s = dpi / PDF_POINTS_PER_INCH
    return (bbox[0] * s, bbox[1] * s, bbox[2] * s, bbox[3] * s)


def bbox_pixels_to_points(bbox: BBox, dpi: float) -> BBox:
    s = PDF_POINTS_PER_INCH / dpi
    return (bbox[0] * s, bbox[1] * s, bbox[2] * s, bbox[3] * s)
