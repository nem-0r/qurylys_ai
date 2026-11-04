"""Table extraction from a PDF text layer, deterministic-first.

1. **Ruled grid**: PyMuPDF ``page.find_tables()`` (``lines`` strategy) gives the cell rectangles;
   the cell text is rebuilt from the page words inside each rectangle (``Table.extract()``
   drops spaces on some fonts, so it is not used). Only unrotated pages use this path.
2. **Borderless fallback**: word geometry. Words are grouped into visual rows, words closer
   than ``gap`` are merged into phrases, the first row whose phrases match >= 3 header roles
   defines column bands (midpoints between neighbouring header phrases) and every phrase is
   assigned to the band it overlaps most.

Every cell keeps its bbox (displayed space, PDF points, top-left origin; docs/DATA_MODEL.md).
The module never interprets numbers; see ``extraction/rules/boq.py``.
"""

# mypy: disable-error-code="no-untyped-call,no-any-return"
from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

from qurylys.document_processing import pdf
from qurylys.document_processing.tables.vocab import header_role, is_header_roles

BBox = tuple[float, float, float, float]
MODE_RULED = "ruled"
MODE_BORDERLESS = "borderless"
MAX_TABLE_PAGES = 200
MAX_SECONDS = 60.0
# A vertical gap above this multiple of the median row pitch ends a borderless table.
BORDERLESS_END_GAP = 2.5


@dataclass(frozen=True)
class Word:
    text: str
    bbox: BBox


@dataclass(frozen=True)
class Cell:
    text: str
    bbox: BBox | None  # None: merged away or empty region


@dataclass(frozen=True)
class TableRow:
    page_no: int
    cells: tuple[Cell, ...]
    bbox: BBox


@dataclass(frozen=True)
class Carry:
    """Header geometry carried to the following pages of a table without a repeated header."""

    mode: str
    roles: dict[int, str]
    col_count: int
    bands: tuple[tuple[float, float], ...] = ()


@dataclass
class ExtractedTable:
    page_no: int
    mode: str
    roles: dict[int, str]  # column index -> role
    rows: list[TableRow]  # data rows only (the header row is excluded)
    header: TableRow | None
    bbox: BBox
    carry: Carry | None = None


@dataclass
class TablesResult:
    tables: list[ExtractedTable] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    pages_scanned: int = 0


# --------------------------------------------------------------------------- geometry


def _union(boxes: list[BBox]) -> BBox:
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def page_words(page: pymupdf.Page) -> list[Word]:
    out: list[Word] = []
    for w in page.get_text("words"):
        text = str(w[4]).strip()
        if text:
            out.append(Word(text, pdf.to_displayed_bbox((w[0], w[1], w[2], w[3]), page)))
    return out


def _lines_of(words: list[Word]) -> list[list[Word]]:
    """Group words into visual lines by vertical centre."""
    if not words:
        return []
    heights = [w.bbox[3] - w.bbox[1] for w in words]
    tol = 0.5 * statistics.median(heights)
    ordered = sorted(words, key=lambda w: (w.bbox[1] + w.bbox[3]) / 2)
    lines: list[list[Word]] = [[ordered[0]]]
    centre = (ordered[0].bbox[1] + ordered[0].bbox[3]) / 2
    for w in ordered[1:]:
        c = (w.bbox[1] + w.bbox[3]) / 2
        if abs(c - centre) <= tol:
            lines[-1].append(w)
            centre = statistics.fmean((x.bbox[1] + x.bbox[3]) / 2 for x in lines[-1])
        else:
            lines.append([w])
            centre = c
    return [sorted(ln, key=lambda w: w.bbox[0]) for ln in lines]


def _join(words: list[Word]) -> str:
    return " ".join(" ".join(w.text for w in ln) for ln in _lines_of(words))


def _centre(b: BBox) -> tuple[float, float]:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _inside(point: tuple[float, float], b: BBox) -> bool:
    return b[0] <= point[0] <= b[2] and b[1] <= point[1] <= b[3]


# --------------------------------------------------------------------------- ruled grid


def _roles_from_header(cells: tuple[Cell, ...]) -> dict[int, str]:
    roles: dict[int, str] = {}
    seen: set[str] = set()
    for i, c in enumerate(cells):
        role = header_role(c.text) if c.text else None
        if role and role not in seen:
            roles[i] = role
            seen.add(role)
    return roles


MIN_RULINGS = 6


def _rulings_in(page: pymupdf.Page, box: BBox) -> int:
    """Number of stroked vector paths (lines / rectangles) touching ``box``."""
    area = pymupdf.Rect(box)
    return sum(
        1
        for d in page.get_drawings()
        if d.get("rect") is not None and d["rect"].intersects(area) and d.get("color") is not None
    )


def _grid_tables(
    page: pymupdf.Page, page_no: int, words: list[Word], carry: Carry | None
) -> list[ExtractedTable]:
    # use_layout=False: PyMuPDF >= 1.27 otherwise calls page.get_layout(), which lazily imports
    # pymupdf.layout (shipped by pymupdf-layout/pymupdf4llm) and with it onnxruntime plus the
    # layout model (+~200 MB RSS, hundreds of ms per fresh process), and which may drop
    # candidate tables the model does not see. The 'lines' strategy below does not need it, and
    # it makes results independent of whether the optional layout package is installed.
    found = page.find_tables(use_layout=False)
    out: list[ExtractedTable] = []
    for table in found.tables:
        tb0 = table.bbox
        if _rulings_in(page, (tb0[0], tb0[1], tb0[2], tb0[3])) < MIN_RULINGS:
            continue  # find_tables guessed a table from text alone: use word clustering
        rows: list[TableRow] = []
        for row in table.rows:
            cells: list[Cell] = []
            for bb in row.cells:
                if bb is None:
                    cells.append(Cell("", None))
                    continue
                box: BBox = (float(bb[0]), float(bb[1]), float(bb[2]), float(bb[3]))
                inside = [w for w in words if _inside(_centre(w.bbox), box)]
                cells.append(Cell(_join(inside), box))
            rb = row.bbox
            rows.append(
                TableRow(
                    page_no, tuple(cells), (float(rb[0]), float(rb[1]), float(rb[2]), float(rb[3]))
                )
            )
        if not rows:
            continue
        tb = table.bbox
        bbox: BBox = (float(tb[0]), float(tb[1]), float(tb[2]), float(tb[3]))
        header_at = next(
            (
                i
                for i, r in enumerate(rows[:3])
                if is_header_roles(set(_roles_from_header(r.cells).values()))
            ),
            None,
        )
        if header_at is not None:
            roles = _roles_from_header(rows[header_at].cells)
            header = rows[header_at]
            data = rows[header_at + 1 :]
        elif (
            carry is not None and carry.mode == MODE_RULED and carry.col_count == len(rows[0].cells)
        ):
            roles, header, data = dict(carry.roles), None, rows
        else:
            continue
        out.append(
            ExtractedTable(
                page_no, MODE_RULED, roles, data, header, bbox,
                Carry(MODE_RULED, roles, len(rows[0].cells)),
            )
        )  # fmt: skip
    return out


# --------------------------------------------------------------------------- borderless


@dataclass(frozen=True)
class _Phrase:
    text: str
    bbox: BBox


def _phrases(line: list[Word], gap: float) -> list[_Phrase]:
    out: list[list[Word]] = [[line[0]]]
    for w in line[1:]:
        if w.bbox[0] - out[-1][-1].bbox[2] <= gap:
            out[-1].append(w)
        else:
            out.append([w])
    return [_Phrase(" ".join(w.text for w in grp), _union([w.bbox for w in grp])) for grp in out]


def _bands(header_phrases: list[tuple[int, _Phrase]]) -> list[tuple[float, float]]:
    """Column bands: midpoints between the right edge of a header phrase and the left edge of the
    next one; the first and last band are open-ended."""
    bands: list[tuple[float, float]] = []
    for i, (_, ph) in enumerate(header_phrases):
        lo = float("-inf") if i == 0 else (header_phrases[i - 1][1].bbox[2] + ph.bbox[0]) / 2
        hi = (
            float("inf")
            if i == len(header_phrases) - 1
            else (ph.bbox[2] + header_phrases[i + 1][1].bbox[0]) / 2
        )
        bands.append((lo, hi))
    return bands


def _band_of(
    ph: _Phrase, bands: tuple[tuple[float, float], ...] | list[tuple[float, float]]
) -> int:
    best, best_overlap = 0, -1.0
    for i, (lo, hi) in enumerate(bands):
        overlap = min(ph.bbox[2], hi) - max(ph.bbox[0], lo)
        if overlap > best_overlap:
            best, best_overlap = i, overlap
    return best


def _borderless_table(
    words: list[Word], page_no: int, carry: Carry | None
) -> ExtractedTable | None:
    lines = _lines_of(words)
    if not lines:
        return None
    heights = [w.bbox[3] - w.bbox[1] for w in words]
    gap = max(5.0, 0.8 * statistics.median(heights))
    line_phrases = [_phrases(ln, gap) for ln in lines]

    header_idx: int | None = None
    header_cols: list[tuple[int, _Phrase]] = []
    for i, phs in enumerate(line_phrases):
        cols = [(j, p) for j, p in enumerate(phs) if header_role(p.text)]
        roles = {header_role(p.text) for _, p in cols}
        if is_header_roles({r for r in roles if r}):
            header_idx, header_cols = i, cols
            break

    roles_by_col: dict[int, str]
    bands: tuple[tuple[float, float], ...]
    if header_idx is not None:
        seen: set[str] = set()
        uniq: list[tuple[int, _Phrase]] = []
        for j, p in header_cols:
            r = header_role(p.text)
            if r and r not in seen:
                seen.add(r)
                uniq.append((j, p))
        uniq.sort(key=lambda t: t[1].bbox[0])
        roles_by_col = {k: header_role(p.text) or "" for k, (_, p) in enumerate(uniq)}
        bands = tuple(_bands(uniq))
        start = header_idx + 1
        header_row = TableRow(
            page_no,
            tuple(Cell(p.text, p.bbox) for _, p in uniq),
            _union([p.bbox for _, p in uniq]),
        )
    elif carry is not None and carry.mode == MODE_BORDERLESS and carry.bands:
        roles_by_col, bands, start, header_row = dict(carry.roles), carry.bands, 0, None
    else:
        return None

    rows: list[TableRow] = []
    prev_bottom: float | None = None
    pitches: list[float] = []
    for phs in line_phrases[start:]:
        top = min(p.bbox[1] for p in phs)
        bottom = max(p.bbox[3] for p in phs)
        if prev_bottom is not None:
            pitch = top - prev_bottom
            ref = statistics.median(pitches) if pitches else None
            if ref is not None and pitch > max(ref * BORDERLESS_END_GAP, ref + 12.0):
                break
            pitches.append(max(pitch, 0.0) + (bottom - top))
        prev_bottom = bottom
        per_col: list[list[_Phrase]] = [[] for _ in bands]
        for p in phs:
            per_col[_band_of(p, bands)].append(p)
        cells = tuple(
            Cell(" ".join(p.text for p in grp), _union([p.bbox for p in grp]))
            if grp
            else Cell("", None)
            for grp in per_col
        )
        rows.append(TableRow(page_no, cells, _union([p.bbox for p in phs])))
    if not rows:
        return None
    boxes = [r.bbox for r in rows] + ([header_row.bbox] if header_row else [])
    return ExtractedTable(
        page_no, MODE_BORDERLESS, roles_by_col, rows, header_row, _union(boxes),
        Carry(MODE_BORDERLESS, roles_by_col, len(bands), bands),
    )  # fmt: skip


# --------------------------------------------------------------------------- public API


def _has_header_vocab(words: list[Word]) -> bool:
    roles = {r for w in words if (r := header_role(w.text))}
    return is_header_roles(roles)


def extract_page_tables(
    page: pymupdf.Page, page_no: int, carry: Carry | None = None
) -> list[ExtractedTable]:
    """BoQ-like tables of one page: ruled grid first, then borderless word clustering."""
    words = page_words(page)
    if not words:
        return []
    if carry is None and not _has_header_vocab(words):
        return []  # cheap pre-check: skip find_tables on pages without BoQ header words
    if page.rotation == 0:
        grid = _grid_tables(page, page_no, words, carry)
        if grid:
            return grid
    tbl = _borderless_table(words, page_no, carry)
    return [tbl] if tbl else []


def extract_tables(
    pdf_path: str | Path, *, max_pages: int = MAX_TABLE_PAGES, max_seconds: float = MAX_SECONDS
) -> TablesResult:
    """All BoQ-like tables of the document. Page failures are isolated and reported."""
    result = TablesResult()
    deadline = time.monotonic() + max_seconds
    carry: Carry | None = None
    with pdf.open_pdf(pdf_path) as doc:
        if doc.page_count > max_pages:  # never a silent truncation: the result is incomplete
            result.errors.append(
                f"limit_exceeded: only the first {max_pages} of {doc.page_count} pages were "
                "scanned for tables"
            )
        for n in range(1, min(doc.page_count, max_pages) + 1):
            if time.monotonic() > deadline:
                result.errors.append(f"page {n}: limit_exceeded: table time budget exhausted")
                break
            try:
                page = doc.load_page(n - 1)
                tables = extract_page_tables(page, n, carry)
            except Exception as exc:  # per-page isolation; recorded, not swallowed
                result.errors.append(f"page {n}: {type(exc).__name__}: {exc}")
                continue
            result.pages_scanned += 1
            carry = tables[-1].carry if tables else None  # a table continues only on the next page
            result.tables.extend(tables)
    return result


def table_as_dicts(table: ExtractedTable) -> list[dict[str, Any]]:  # debugging aid
    return [
        {table.roles.get(i, f"col{i}"): c.text for i, c in enumerate(r.cells)} for r in table.rows
    ]
