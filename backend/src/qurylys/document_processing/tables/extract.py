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

# ruff: noqa: RUF003
# mypy: disable-error-code="no-untyped-call,no-any-return"
from __future__ import annotations

import itertools
import os
import re
import statistics
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pymupdf

from qurylys.document_processing import pdf
from qurylys.document_processing.tables.numbers import parse_number
from qurylys.document_processing.tables.units import (
    FLAG_COUNTED,
    is_exact_unit,
    normalize_unit,
    normalize_unit_ex,
    split_trailing_unit,
)
from qurylys.document_processing.tables.vocab import (
    header_kind,
    header_role,
    is_header_roles,
    is_thousand_unit,
    is_thousand_unit_note,
)

BBox = tuple[float, float, float, float]
MODE_RULED = "ruled"
MODE_BORDERLESS = "borderless"
MAX_TABLE_PAGES = 200  # default; override with QURYLYS_TABLE_MAX_PAGES (1..5000)
TABLE_PAGES_ENV = "QURYLYS_TABLE_MAX_PAGES"
TABLE_PAGES_CEILING = 5000
MAX_SECONDS = 60.0
# Scanned pages read through OCR word boxes: page cap per document and time budget per page.
OCR_TABLE_PAGES_ENV = "QURYLYS_OCR_TABLE_MAX_PAGES"
# EXPERIMENTAL, OFF by default: on the real public corpus it recovered 0 rows from the only
# scanned estimate pages and produced junk rows on a synthetic KK local-estimate scan.
MAX_OCR_TABLE_PAGES = 0
OCR_TABLE_PAGES_CEILING = 500
OCR_PAGE_SECONDS = 20.0
# A vertical gap above this multiple of the median row pitch ends a borderless table.
BORDERLESS_END_GAP = 2.5


def table_page_cap() -> int:
    """Pages scanned for tables per document: ``QURYLYS_TABLE_MAX_PAGES`` (clamped to
    1..5000) or the default. A bad value falls back to the default, never to 'unlimited'."""
    raw = os.environ.get(TABLE_PAGES_ENV)
    if raw is None or not raw.strip():
        return MAX_TABLE_PAGES
    try:
        n = int(raw.strip())
    except ValueError:
        return MAX_TABLE_PAGES
    return min(max(n, 1), TABLE_PAGES_CEILING)


def ocr_table_page_cap() -> int:
    """Scanned pages read for tables per document: ``QURYLYS_OCR_TABLE_MAX_PAGES`` (clamped to
    0..500; 0 disables OCR tables) or the default. A bad value falls back to the default."""
    raw = os.environ.get(OCR_TABLE_PAGES_ENV)
    if raw is None or not raw.strip():
        return MAX_OCR_TABLE_PAGES
    try:
        n = int(raw.strip())
    except ValueError:
        return MAX_OCR_TABLE_PAGES
    return min(max(n, 0), OCR_TABLE_PAGES_CEILING)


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
    schema: str = "item"
    confidence: float = 0.0
    header_texts: tuple[tuple[int, str], ...] = ()
    unit_left: float | None = None  # left edge of the unit column text (borderless)
    cost_unit_evidence: str = ""  # "header" | "page_note": amounts are in thousands


@dataclass
class ExtractedTable:
    page_no: int
    mode: str
    roles: dict[int, str]  # column index -> role
    rows: list[TableRow]  # data rows only (the header row is excluded)
    header: TableRow | None
    bbox: BBox
    carry: Carry | None = None
    # Column mapping record: ``schema`` is item | quantity_statement | resource | summary; only
    # the first two become BoQ lines. ``confidence`` is the share of header columns that mapped
    # to a role; ``header_texts`` keeps the (multi-line) header text of every column.
    schema: str = "item"
    confidence: float = 0.0
    header_texts: dict[int, str] = field(default_factory=dict)
    # Evidence that the money columns are printed in thousands of tenge: "header" (the column
    # captions say so) or "page_note" (a standalone unit note such as "(в тыс. тенге)" on the
    # page). Empty: no evidence. The values are never rescaled.
    cost_unit_evidence: str = ""
    # "header": roles read from the column captions; "arithmetic": the money/quantity roles were
    # re-assigned because the rows prove another assignment (see ``_arithmetic_roles``)
    roles_source: str = "header"


@dataclass
class TablesResult:
    tables: list[ExtractedTable] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    pages_scanned: int = 0
    pages_total: int = 0
    page_cap: int = 0
    pages_skipped: int = 0  # pages beyond the cap, never scanned
    # Every page whose tables were NOT read: beyond the cap, past the time budget, or failed.
    unread_pages: list[int] = field(default_factory=list)
    # Pages whose tables were read from OCR word boxes (a subset of ``pages_scanned``).
    ocr_pages_read: list[int] = field(default_factory=list)
    # Pages of an estimate program's source-data printout (see :func:`is_source_listing`):
    # scanned, deliberately not read as a table.
    listing_pages: list[int] = field(default_factory=list)


# An estimate program's source-data printout ("ИСХОДНЫЕ ДАННЫЕ" of АВС): records like
# ``152 С1221-102-0101'0,265.8+0,127.2=Ф2''Блок для стен'м3*`` in two text columns. The
# quantities there are formulas and the prices are absent; column clustering turns the two
# record columns into a fake table. A record is ``'<formula>''<text>`` or ``'<unit>*``.
_LISTING_RECORD = re.compile(r"'[^'\n]*''|'[^'\n]{0,40}\*\s*$", re.MULTILINE)
LISTING_MIN_RECORDS = 8


def is_source_listing(text: str) -> bool:
    """The page text is a source-data printout of an estimate program (not a BoQ table)."""
    return len(_LISTING_RECORD.findall(text)) >= LISTING_MIN_RECORDS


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


def _assign_roles(texts: dict[int, str]) -> tuple[dict[int, str], float]:
    """Column -> role (first column wins a role) and the share of non-empty header columns that
    mapped."""
    roles: dict[int, str] = {}
    seen: set[str] = set()
    for i in sorted(texts):
        role = header_role(texts[i]) if texts[i].strip() else None
        if role and role not in seen:
            roles[i] = role
            seen.add(role)
    nonempty = sum(1 for t in texts.values() if t.strip())
    return roles, (round(len(roles) / nonempty, 2) if nonempty else 0.0)


def _schema_for(roles: dict[int, str], texts: dict[int, str]) -> str:
    return header_kind([texts[i] for i in sorted(roles)])


def _roles_from_header(cells: tuple[Cell, ...]) -> dict[int, str]:
    return _assign_roles({i: c.text for i, c in enumerate(cells)})[0]


_NUMERIC_CELL = re.compile(r"^[\d\s.,]+$")
_HEADER_NOISE = re.compile(
    r"(тенге|теңге|тнг|в\s*т\.?\s*ч|единиц|всего|общ|зарплат|оплат|эксплуат|машин|материал|"
    r"на\s+ед|за\s+ед|тг)",
    re.IGNORECASE,
)


MIN_ROWS_FOR_GATE = 4
MIN_NUMERIC_SHARE = 0.25
MIN_ARITHMETIC_ROWS_RESCUE = 3
ARITHMETIC_TOLERANCE = Decimal("0.01")
MIN_ARITHMETIC_SHARE = 0.8


# A table whose header mapped poorly (column_confidence below LOW_CONFIDENCE) must prove itself
# by its rows: at least this share of rows carries a parseable quantity AND a price or a total.
LOW_CONFIDENCE = 0.5
MIN_PRICED_SHARE_LOW_CONFIDENCE = 0.25


def _parses(row: TableRow, col: int | None) -> bool:
    return (
        col is not None
        and col < len(row.cells)
        and parse_number(row.cells[col].text).value is not None
    )


def _arithmetic_rows(rows: list[TableRow], col: dict[str, int]) -> tuple[int, int]:
    """(rows whose quantity x unit price equals the total, rows with all three numbers)."""
    qty, price, total = col.get("quantity"), col.get("unit_price"), col.get("line_total")
    if qty is None or price is None or total is None:
        return 0, 0
    ok = complete = 0
    for r in rows:
        if max(qty, price, total) >= len(r.cells):
            continue
        q, p, t = (parse_number(r.cells[i].text).value for i in (qty, price, total))
        if q is None or p is None or t is None:
            continue
        complete += 1
        product = q * p
        if product and abs(product - t) <= ARITHMETIC_TOLERANCE * max(abs(product), abs(t)):
            ok += 1
    return ok, complete


_MONEY_ROLES = ("quantity", "unit_price", "line_total")
ROLE_CHECK_MIN_ROWS = 5  # rows that must reconcile under the better assignment
ROLE_CHECK_MIN_NUMERIC = 0.3  # share of filled rows a candidate column must hold numbers in


def _arithmetic_roles(roles: dict[int, str], rows: list[TableRow]) -> dict[int, str] | None:
    """Roles with quantity / unit price / total re-assigned when the rows prove it, else None.

    A misread header (glued captions, a caption leaking into the neighbouring column) maps the
    money columns wrongly while every row of the table says otherwise. Every ordered triple of
    numeric columns that the header left numeric or unassigned is tried; the one under which
    quantity x price = total holds in the most rows wins, if it reconciles at least
    ROLE_CHECK_MIN_ROWS rows, at least twice as many as the header assignment (+2) and most
    of its complete rows. Code, row-number, description and unit columns are never touched."""
    filled = [r for r in rows if any(c.text.strip() for c in r.cells)]
    if len(filled) < ROLE_CHECK_MIN_ROWS:
        return None
    ncols = max(len(r.cells) for r in filled)
    values: list[list[Decimal | None]] = [
        [parse_number(r.cells[i].text).value if i < len(r.cells) else None for i in range(ncols)]
        for r in filled
    ]
    cands = [
        i
        for i in range(ncols)
        if roles.get(i) in (None, *_MONEY_ROLES)
        and sum(v[i] is not None for v in values) >= ROLE_CHECK_MIN_NUMERIC * len(filled)
    ]
    if len(cands) < 3 or len(cands) > 8:
        return None

    def score(q: int, p: int, t: int) -> tuple[int, int]:
        ok = complete = 0
        for v in values:
            a, b, c = v[q], v[p], v[t]
            if a is None or b is None or c is None:
                continue
            complete += 1
            prod = a * b
            if prod and abs(prod - c) <= ARITHMETIC_TOLERANCE * max(abs(prod), abs(c)):
                ok += 1
        return ok, complete

    col = {r: i for i, r in roles.items() if r in _MONEY_ROLES}
    current = (
        score(col["quantity"], col["unit_price"], col["line_total"])
        if all(r in col for r in _MONEY_ROLES)
        else (0, 0)
    )
    best: tuple[int, int, int] | None = None
    best_ok, best_complete = -1, 0
    for q, p, t in itertools.permutations(cands, 3):
        ok, complete = score(q, p, t)
        if ok > best_ok:
            best, best_ok, best_complete = (q, p, t), ok, complete
    if best is None or best == tuple(col.get(r) for r in _MONEY_ROLES):
        return None
    if (
        best_ok < ROLE_CHECK_MIN_ROWS
        or best_ok < 2 * current[0] + 2
        or best_ok < MIN_ARITHMETIC_SHARE * best_complete
    ):
        return None
    new = {i: r for i, r in roles.items() if r not in _MONEY_ROLES}
    new.update(dict(zip(best, _MONEY_ROLES, strict=True)))
    return new


def _check_roles(tables: list[ExtractedTable]) -> None:
    """Apply ``_arithmetic_roles`` to the item tables of a page (in place)."""
    for t in tables:
        if t.schema not in ("item", "quantity_statement") or t.cost_unit_evidence:
            continue
        new = _arithmetic_roles(t.roles, t.rows)
        if new is None:
            continue
        t.roles = new
        t.roles_source = "arithmetic"
        if t.carry is not None:
            t.carry = replace(t.carry, roles=dict(new))


# A low-confidence header over numeric rows is also how worker-count, emission or survey tables
# look. A BoQ shows itself by units of measure in its unit column or by line arithmetic; measured
# on the real corpus: all 12 low-confidence non-BoQ pages had neither (0 % units, 0 rows).
MIN_UNIT_SHARE_LOW_CONFIDENCE = 0.3


def _units_or_arithmetic(rows: list[TableRow], col: dict[str, int]) -> bool:
    ok_rows, _ = _arithmetic_rows(rows, col)
    if ok_rows >= MIN_ARITHMETIC_ROWS_RESCUE:
        return True
    unit_col = col.get("unit")
    if unit_col is None:
        return True  # nothing to check against; the priced-row share above decided
    numeric = [r for r in rows if _parses(r, col.get("quantity"))]
    units = sum(
        1
        for r in numeric
        if unit_col < len(r.cells) and normalize_unit(r.cells[unit_col].text) is not None
    )
    return bool(numeric) and units / len(numeric) >= MIN_UNIT_SHARE_LOW_CONFIDENCE


def _gate_schema(
    schema: str, roles: dict[int, str], rows: list[TableRow], confidence: float = 1.0
) -> str:
    """Row semantics on top of the header schema: a table whose quantity column holds numbers in
    almost no row is running text that happened to contain header words (``unrelated``). A
    low-confidence header additionally needs rows with quantity and price/total."""
    if schema not in ("item", "quantity_statement"):
        return schema
    col = {r: i for i, r in reversed(list(roles.items()))}
    if confidence < LOW_CONFIDENCE:
        filled_rows = [r for r in rows if any(c.text.strip() for c in r.cells)]
        priced = sum(
            1
            for r in filled_rows
            if _parses(r, col.get("quantity"))
            and (_parses(r, col.get("unit_price")) or _parses(r, col.get("line_total")))
        )
        if not filled_rows or priced / len(filled_rows) < MIN_PRICED_SHARE_LOW_CONFIDENCE:
            return "unrelated"
        if not _units_or_arithmetic(filled_rows, col):
            return "unrelated"
    if len(rows) < MIN_ROWS_FOR_GATE:
        return schema
    qty_col = next((i for i, r in roles.items() if r == "quantity"), None)
    if qty_col is None:
        return schema
    filled = [r for r in rows if any(c.text.strip() for c in r.cells)]
    numeric = sum(
        1
        for r in filled
        if qty_col < len(r.cells) and parse_number(r.cells[qty_col].text).value is not None
    )
    # Wrapped real estimates are mostly description lines, so quantities sit in a minority of
    # rows. Such a table proves itself by arithmetic: several rows whose quantity x unit price
    # equals the total are an item table, never running text.
    ok_rows, complete_rows = _arithmetic_rows(filled, col)
    if ok_rows >= MIN_ARITHMETIC_ROWS_RESCUE and ok_rows >= MIN_ARITHMETIC_SHARE * complete_rows:
        return schema
    if filled and numeric / len(filled) < MIN_NUMERIC_SHARE:
        return "unrelated"
    return schema


def _is_header_continuation(row: TableRow) -> bool:
    texts = [c.text.strip() for c in row.cells if c.text.strip()]
    if not texts or any(_NUMERIC_CELL.match(t) for t in texts):
        return False
    return any(header_role(t) or _HEADER_NOISE.search(t) for t in texts)


def _is_numbering(tokens: list[str]) -> bool:
    """The column-number row of a form: 1 2 3 ... n (at least four consecutive integers)."""
    if len(tokens) < 4 or not all(t.isdigit() and len(t) <= 2 for t in tokens):
        return False
    nums = [int(t) for t in tokens]
    return nums[0] <= 2 and nums == list(range(nums[0], nums[0] + len(nums)))


def _numbering_width(tokens: list[str]) -> int | None:
    """Column count of a column-number row that may skip merged columns ("1 2 4 5 ... 13"):
    at least five increasing one- or two-digit integers from 1 or 2, gaps of at most 2."""
    if len(tokens) < 5 or not all(t.isdigit() and len(t) <= 2 for t in tokens):
        return None
    nums = [int(t) for t in tokens]
    if nums[0] > 2 or any(not 0 < b - a <= 2 for a, b in itertools.pairwise(nums)):
        return None
    return len(nums)


# A continuation page that prints its own column-number row of another width holds a different
# table (a carried "Гидрологические характеристики" must not swallow the next "Ведомость").
OTHER_TABLE_SCAN_LINES = 40
OTHER_TABLE_MIN_WIDTH_DIFF = 2


def _starts_other_table(lines: list[list[Word]], carry: Carry) -> bool:
    for ln in lines[:OTHER_TABLE_SCAN_LINES]:
        width = _numbering_width([w.text for w in ln])
        if width is not None:
            return abs(width - len(carry.bands)) >= OTHER_TABLE_MIN_WIDTH_DIFF
    return False


def _row_header_texts(rows: list[TableRow], ncols: int) -> dict[int, str]:
    """Joined header text per column over several header rows. A spanning cell (PyMuPDF yields
    ``None`` for the columns it covers) lends its text to every column it spans."""
    parts: dict[int, list[str]] = {i: [] for i in range(ncols)}
    for r in rows:
        carry_text = ""
        for i in range(ncols):
            c = r.cells[i] if i < len(r.cells) else Cell("", None)
            txt = " ".join(c.text.split())
            if txt:
                parts[i].append(txt)
                carry_text = txt
            elif c.bbox is None and carry_text:
                parts[i].append(carry_text)
            else:
                carry_text = ""
    return {i: " ".join(p) for i, p in parts.items()}


def _find_ruled_header(rows: list[TableRow]) -> tuple[int, int, dict[int, str]] | None:
    """(header_start, data_start, header texts) of a ruled table, or None. The column-number row
    ends the header block when present; otherwise the header is the first row with enough
    vocabulary plus any continuation rows below it."""
    ncols = max(len(r.cells) for r in rows)
    for n, r in enumerate(rows[:7]):
        if n >= 1 and _is_numbering([c.text.strip() for c in r.cells if c.text.strip()]):
            texts = _row_header_texts(rows[:n], ncols)
            roles, _ = _assign_roles(texts)
            if is_header_roles(set(roles.values())):
                return 0, n + 1, texts
            break
    for i, r in enumerate(rows[:3]):
        single = _assign_roles(_row_header_texts([r], ncols))[0]
        if is_header_roles(set(single.values())):
            end = i + 1
            while end < len(rows) and end - i < 4 and _is_header_continuation(rows[end]):
                end += 1
            return i, end, _row_header_texts(rows[i:end], ncols)
    for k in (2, 3):  # vocabulary spread over the first k rows
        texts = _row_header_texts(rows[:k], ncols)
        if len(rows) > k and is_header_roles(set(_assign_roles(texts)[0].values())):
            return 0, k, texts
    return None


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
        ncols = max(len(r.cells) for r in rows)
        found_header = _find_ruled_header(rows)
        if found_header is not None:
            h0, data0, texts = found_header
            roles, conf = _assign_roles(texts)
            header = rows[max(data0 - 1, h0)]
            data = rows[data0:]
            schema = _schema_for(roles, texts)
        elif carry is not None and carry.mode == MODE_RULED and carry.col_count == ncols:
            roles, header, data = dict(carry.roles), None, rows
            texts, conf, schema = dict(carry.header_texts), carry.confidence, carry.schema
        else:
            continue
        out.append(
            ExtractedTable(
                page_no, MODE_RULED, roles, data, header, bbox,
                Carry(MODE_RULED, roles, ncols, (), schema, conf, tuple(texts.items())),
                _gate_schema(schema, roles, data, conf), conf, dict(texts),
            )
        )  # fmt: skip
    return out


# --------------------------------------------------------------------------- borderless


@dataclass(frozen=True)
class _Phrase:
    text: str
    bbox: BBox
    words: tuple[Word, ...] = ()


def _phrases(line: list[Word], gap: float) -> list[_Phrase]:
    out: list[list[Word]] = [[line[0]]]
    for w in line[1:]:
        if w.bbox[0] - out[-1][-1].bbox[2] <= gap:
            out[-1].append(w)
        else:
            out.append([w])
    return [
        _Phrase(" ".join(w.text for w in grp), _union([w.bbox for w in grp]), tuple(grp))
        for grp in out
    ]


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


# Header captions are cut into phrases at gaps wider than this share of the text height; a tighter
# second pass separates captions printed close together (unit and quantity captions side by side).
PHRASE_GAP_FACTORS = (0.8, 0.4)
CAPTION_LINES_BELOW = 3


def _borderless_by_header(
    lines: list[list[Word]], words: list[Word], page_no: int, carry: Carry | None
) -> ExtractedTable | None:
    for factor in PHRASE_GAP_FACTORS:
        table = _borderless_by_header_gap(lines, words, page_no, carry, factor)
        if table is not None:
            return table
    return None


def _borderless_by_header_gap(
    lines: list[list[Word]],
    words: list[Word],
    page_no: int,
    carry: Carry | None,
    gap_factor: float,
) -> ExtractedTable | None:
    heights = [w.bbox[3] - w.bbox[1] for w in words]
    gap = max(3.0 if gap_factor < 0.8 else 5.0, gap_factor * statistics.median(heights))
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
    texts: dict[int, str]
    conf: float
    schema: str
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
        texts = {k: p.text for k, (_, p) in enumerate(uniq)}
        conf = 1.0
        schema = header_kind([p.text for _, p in uniq])
        bands = tuple(_bands(uniq))
        start = header_idx + 1
        # caption lines under the header ("тыс. тенге", "работ и затрат") belong to the column
        # texts; roles and schema above were decided on the header line alone
        for ph_line in line_phrases[start : start + CAPTION_LINES_BELOW]:
            if any(re.search(r"\d", p.text) for p in ph_line):
                break
            for p in ph_line:
                k = _band_of(p, bands)
                texts[k] = f"{texts[k]} {p.text}"
        header_row = TableRow(
            page_no,
            tuple(Cell(p.text, p.bbox) for _, p in uniq),
            _union([p.bbox for _, p in uniq]),
        )
    elif carry is not None and carry.mode == MODE_BORDERLESS and carry.bands:
        roles_by_col, bands, start, header_row = dict(carry.roles), carry.bands, 0, None
        texts, conf, schema = dict(carry.header_texts), carry.confidence, carry.schema
    else:
        return None

    staged: Staged = []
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
        per_col: list[list[Word]] = [[] for _ in bands]
        for p in phs:
            per_col[_band_of(p, bands)].extend(p.words)
        staged.append((per_col, _union([p.bbox for p in phs])))
    rows, unit_left = _staged_rows(
        staged, page_no, roles_by_col, carry.unit_left if carry else None
    )
    if not rows:
        return None
    boxes = [r.bbox for r in rows] + ([header_row.bbox] if header_row else [])
    return ExtractedTable(
        page_no, MODE_BORDERLESS, roles_by_col, rows, header_row, _union(boxes),
        Carry(
            MODE_BORDERLESS, roles_by_col, len(bands), bands, schema, conf, tuple(texts.items()),
            unit_left,
        ),
        _gate_schema(schema, roles_by_col, rows, conf), conf, dict(texts),
    )  # fmt: skip


def _separators(
    centres: list[float], data_lines: list[list[Word]]
) -> tuple[tuple[float, float], ...]:
    """Column bands around the column-number centres. Between two neighbouring centres the cut
    goes through the widest stretch covered by the fewest data lines: a clean gap is covered by
    none, and a few full-width note lines (coefficients, remarks) cannot hide it. Midpoint when
    there is no stretch at all."""
    cuts: list[float] = []
    for lo, hi in itertools.pairwise(centres):
        events: list[tuple[float, int]] = []
        for ln in data_lines:
            cur_a: float | None = None
            cur_b = 0.0
            for a, b in sorted(
                (max(w.bbox[0], lo), min(w.bbox[2], hi))
                for w in ln
                if w.bbox[2] > lo and w.bbox[0] < hi
            ):  # one count per line: overlapping spans of a line are merged
                if cur_a is not None and a <= cur_b:
                    cur_b = max(cur_b, b)
                    continue
                if cur_a is not None:
                    events += [(cur_a, 1), (cur_b, -1)]
                cur_a, cur_b = a, b
            if cur_a is not None:
                events += [(cur_a, 1), (cur_b, -1)]
        events.sort()
        points = [lo, *(x for x, _ in events), hi]
        counts = [0]
        for _, delta in events:
            counts.append(counts[-1] + delta)
        counts.append(0)
        # segment k spans points[k]..points[k + 1] with coverage counts[k]
        low = min(counts[k] for k in range(len(points) - 1) if points[k + 1] > points[k])
        best, best_w = (lo + hi) / 2, 0.0
        run_start: float | None = None
        for k in range(len(points) - 1):
            width = points[k + 1] - points[k]
            if width <= 0:
                continue
            if counts[k] == low:
                if run_start is None:
                    run_start = points[k]
                if points[k + 1] - run_start > best_w:
                    best_w = points[k + 1] - run_start
                    best = (run_start + points[k + 1]) / 2
            else:
                run_start = None
        cuts.append(best)
    edges = [float("-inf"), *cuts, float("inf")]
    return tuple(itertools.pairwise(edges))


# Vertical cell borders: stroked lines or thin filled bars (Word / estimate exports draw a grid
# as filled rectangles, which find_tables does not read, so such pages take the borderless path).
RULING_MAX_THICKNESS = 1.5
RULING_MIN_LENGTH = 5.0
# a border must run down a good part of the data rows to fix a column cut
RULING_MIN_COVER = 0.5


def _vertical_rulings(page: pymupdf.Page) -> list[tuple[float, float, float]]:
    """(x, y0, y1) of thin vertical strokes and filled bars of the page."""
    out: list[tuple[float, float, float]] = []
    for d in page.get_drawings():
        for item in d.get("items", ()):
            if item[0] == "l":
                a, b = item[1], item[2]
                if abs(a.x - b.x) <= RULING_MAX_THICKNESS and abs(a.y - b.y) >= RULING_MIN_LENGTH:
                    out.append(((a.x + b.x) / 2, min(a.y, b.y), max(a.y, b.y)))
            elif item[0] == "re":
                r = item[1]
                if r.width <= RULING_MAX_THICKNESS and r.height >= RULING_MIN_LENGTH:
                    out.append(((r.x0 + r.x1) / 2, r.y0, r.y1))
    return out


def _snap_to_rulings(
    bands: tuple[tuple[float, float], ...],
    centres: list[float],
    verticals: Sequence[tuple[float, float, float]],
    data_lines: list[list[Word]],
) -> tuple[tuple[float, float], ...]:
    """Move each column cut onto the printed border between the two column numbers.

    A text-gap cut drifts when a long description line runs up to the next column (the last
    word "10" of "... грузоподъёмностью 10" lands in the unit cell). A border drawn between the
    two column-number centres along most of the data rows is where the cell really ends; with
    several such borders the one nearest the text-gap cut wins. Without borders nothing moves."""
    if not verticals or not data_lines or len(bands) != len(centres):
        return bands
    top = min(w.bbox[1] for w in data_lines[0])
    bottom = max(w.bbox[3] for w in data_lines[-1])
    if bottom <= top:
        return bands
    cover: dict[int, tuple[float, float]] = {}  # rounded x -> (x of the border, covered height)
    for x, y0, y1 in verticals:
        span = min(y1, bottom) - max(y0, top)
        if span > 0:
            first_x, covered = cover.get(round(x), (x, 0.0))
            cover[round(x)] = (first_x, covered + span)
    lines_x = [x for x, c in cover.values() if c >= RULING_MIN_COVER * (bottom - top)]
    if not lines_x:
        return bands
    cuts = [hi for _, hi in bands[:-1]]
    for i, (lo, hi) in enumerate(itertools.pairwise(centres)):
        between = [x for x in lines_x if lo < x < hi]
        if between:
            cuts[i] = min(between, key=lambda x: abs(x - cuts[i]))
    edges = [float("-inf"), *cuts, float("inf")]
    return tuple(itertools.pairwise(edges))


def _band_of_word(w: Word, bands: tuple[tuple[float, float], ...]) -> int:
    x = (w.bbox[0] + w.bbox[2]) / 2
    for i, (lo, hi) in enumerate(bands):
        if lo <= x < hi:
            return i
    return len(bands) - 1


# Multi-level headers (group headers over per-unit / total cost columns, wrapped three or four
# lines deep and vertically staggered) span more than eight text lines. Up to PLAIN_HEADER_LINES
# lines are taken as they are; deeper lines must look like header text, so the form title,
# "compiled in prices of ..." and the summary figures above the table do not leak in.
PLAIN_HEADER_LINES = 8
MAX_HEADER_LINES = 16
NUMBER_ROW_PADDING = 2.0
REPEATED_NUMBERING_SCAN_LINES = 8
HEADER_PHRASE_MAX_WORDS = 5
_DECIMAL_TOKEN = re.compile(r"^\d+[.,]\d+$")


_NOT_A_CAPTION = re.compile(r"составлен|\d{1,2}\.\d{1,2}\.\d{4}", re.IGNORECASE)


def _looks_like_header_line(line: list[Word], height: float, *, deep: bool) -> bool:
    """False for a line that is not a column caption: a figure, the "compiled in prices of ..."
    line, a date. Deep lines (beyond PLAIN_HEADER_LINES) also must not hold a long sentence."""
    if any(_DECIMAL_TOKEN.match(w.text) for w in line):
        return False
    if _NOT_A_CAPTION.search(" ".join(w.text for w in line)):
        return False
    if not deep:
        return True
    gap = max(5.0, 0.8 * height)
    return all(len(ph) <= HEADER_PHRASE_MAX_WORDS for ph in _split_phrases(line, gap))


def _numbered_table(
    lines: list[list[Word]],
    page_no: int,
    carry: Carry | None,
    verticals: Sequence[tuple[float, float, float]] = (),
) -> ExtractedTable | None:
    """Borderless table with a column-number row (1 2 3 ... n): the numbers fix the columns, the
    lines above them (possibly several, with spanning group headers) are the header text."""
    num_at = next(
        (i for i, ln in enumerate(lines) if i >= 1 and _is_numbering([w.text for w in ln])),
        None,
    )
    if num_at is None:
        return None
    all_words = [w for ln in lines for w in ln]
    height = statistics.median(w.bbox[3] - w.bbox[1] for w in all_words)
    # header block: lines directly above the number row, stopped by a larger vertical gap
    top = num_at
    while top > 0 and num_at - top < MAX_HEADER_LINES:
        above, below = lines[top - 1], lines[top]
        gap = min(w.bbox[1] for w in below) - max(w.bbox[3] for w in above)
        # cell padding between the caption block and the column-number row is wider than the
        # line pitch inside the caption
        if gap > (NUMBER_ROW_PADDING * height if top == num_at else height):
            break
        if not _looks_like_header_line(above, height, deep=num_at - top >= PLAIN_HEADER_LINES):
            break  # the block ends at the first line that is not a column caption
        top -= 1
    header_lines = lines[top:num_at]
    if not header_lines:
        return None
    centres = [(w.bbox[0] + w.bbox[2]) / 2 for w in lines[num_at]]
    data_lines = lines[num_at + 1 :]
    bands = _snap_to_rulings(_separators(centres, data_lines[:80]), centres, verticals, data_lines)
    gap_tol = max(5.0, 0.8 * height)
    parts: dict[int, list[str]] = {k: [] for k in range(len(bands))}
    boxes: dict[int, list[BBox]] = {k: [] for k in range(len(bands))}
    header_phrases = [ph for ln in header_lines for ph in _split_phrases(ln, gap_tol)]
    spans = [(ph[0].bbox[0], max(w.bbox[2] for w in ph)) for ph in header_phrases]
    for ln in header_lines:
        for ph in _split_phrases(ln, gap_tol):
            own = _centred_column(ph, centres, spans)
            if own is not None:  # a caption centred in its own cell, as the column number is
                parts[own].append(" ".join(w.text for w in ph))
                boxes[own].extend(w.bbox for w in ph)
                continue
            pieces = _glued_captions(ph, bands)
            if pieces is not None:  # neighbouring captions printed without a gap
                for k, ws in pieces.items():
                    parts[k].append(" ".join(w.text for w in ws))
                    boxes[k].extend(w.bbox for w in ws)
                continue
            spanned = sorted({_band_of_word(w, bands) for w in ph})
            text = " ".join(w.text for w in ph)
            for k in spanned:  # a phrase over several columns is a group header for each
                parts[k].append(text)
                boxes[k].extend(w.bbox for w in ph)
    texts = {k: " ".join(v) for k, v in parts.items()}
    roles, conf = _assign_roles(texts)
    if not is_header_roles(set(roles.values())):
        return None
    schema = _schema_for(roles, texts)
    header_row = TableRow(
        page_no,
        tuple(Cell(texts[k], _union(boxes[k]) if boxes[k] else None) for k in range(len(bands))),
        _union([w.bbox for ln in header_lines for w in ln]),
    )
    rows, unit_left = _borderless_rows(data_lines, bands, page_no, roles)
    if not rows:
        return None
    return ExtractedTable(
        page_no, MODE_BORDERLESS, roles, rows, header_row,
        _union([r.bbox for r in rows] + [header_row.bbox]),
        Carry(
            MODE_BORDERLESS, roles, len(bands), bands, schema, conf, tuple(texts.items()),
            unit_left,
        ),
        _gate_schema(schema, roles, rows, conf), conf, texts,
    )  # fmt: skip


CENTRE_TOLERANCE = 0.25  # share of the distance to the neighbouring column number


def _nearest(centres: list[float], x: float) -> int:
    return min(range(len(centres)), key=lambda i: abs(centres[i] - x))


def _centred_column(
    phrase: list[Word], centres: list[float], captions: Sequence[tuple[float, float]] = ()
) -> int | None:
    """Column of a caption phrase centred on one column number (as cell captions are) that does
    not reach the neighbouring numbers. The data-based cuts can run through a long caption
    ("Шифр позиции норматива, код" over a code column next to a narrow row-number column), so
    such a phrase is placed by its centre, whole. None = not that clear: glued captions, and a
    group header, i.e. a phrase overlapping other captions (``captions``: x-spans) centred on
    other columns ("Общая стоимость" over "всего | зарплата | эксплуатация машин")."""
    x0, x1 = phrase[0].bbox[0], max(w.bbox[2] for w in phrase)
    mid = (x0 + x1) / 2
    k = _nearest(centres, mid)
    if any(a < x1 and b > x0 and _nearest(centres, (a + b) / 2) != k for a, b in captions):
        return None
    lo = centres[k - 1] if k > 0 else float("-inf")
    hi = centres[k + 1] if k + 1 < len(centres) else float("inf")
    if not (lo < x0 and x1 < hi):
        return None
    near = min(
        (abs(centres[k] - centres[j]) for j in (k - 1, k + 1) if 0 <= j < len(centres)),
        default=float("inf"),
    )
    return k if abs(centres[k] - mid) <= CENTRE_TOLERANCE * near else None


def _glued_captions(
    phrase: list[Word], bands: tuple[tuple[float, float], ...]
) -> dict[int, list[Word]] | None:
    """Words of one phrase split by column, when the phrase is really two or more captions
    printed without a gap ("Стоимость единицы Общая стоимость," over the per-unit and the total
    column): at least two of the per-column pieces name a column role, and the roles differ.
    A group header ("Сметная стоимость, тенге" over both cost columns) has at most one such
    piece and stays shared. None = not glued."""
    pieces: dict[int, list[Word]] = {}
    for w in phrase:
        pieces.setdefault(_band_of_word(w, bands), []).append(w)
    if len(pieces) < 2:
        return None
    roles = [header_role(" ".join(w.text for w in ws)) for ws in pieces.values()]
    named = [r for r in roles if r]
    if len(named) < 2 or len(set(named)) != len(named):
        return None
    return pieces


def _split_phrases(line: list[Word], gap: float) -> list[list[Word]]:
    out: list[list[Word]] = [[line[0]]]
    for w in line[1:]:
        if w.bbox[0] - out[-1][-1].bbox[2] <= gap:
            out[-1].append(w)
        else:
            out.append([w])
    return out


# Unit-column repair. A wrapped description that straddles the unit column leaves words in the
# unit cell ("РК т", "мм кг", "с м3"). The unit text of rows whose unit cell is a known unit gives
# the left edge of the unit column; words of a not-a-unit cell that start left of it, and the words
# in front of a trailing known unit, are description. Words only move between the two cells.
UNIT_LEFT_TOLERANCE = 1.0
MIN_CLEAN_UNIT_ROWS = 3
UNIT_LEFT_QUANTILE = 0.1

Staged = list[tuple[list[list[Word]], BBox]]  # per row: words per column, row bbox


def _words_text(words: list[Word]) -> str:
    return " ".join(w.text for w in words)


def _repair_unit_columns(
    staged: Staged, roles: dict[int, str], hint: float | None = None
) -> float | None:
    """Move description words out of the unit cells (in place); returns the unit column's left
    edge estimate (``hint`` when this page has too few clean unit cells to measure it)."""
    unit_col = next((i for i, r in roles.items() if r == "unit"), None)
    desc_col = next((i for i, r in roles.items() if r == "description"), None)
    qty_col = next((i for i, r in roles.items() if r == "quantity"), None)
    if unit_col is None or desc_col is None or unit_col == desc_col:
        return hint
    lefts = sorted(
        min(w.bbox[0] for w in cols[unit_col])
        for cols, _ in staged
        if cols[unit_col]
        and is_exact_unit(_words_text(cols[unit_col]))
        and (qty_col is None or parse_number(_words_text(cols[qty_col])).value is not None)
    )
    edge = hint
    if len(lefts) >= MIN_CLEAN_UNIT_ROWS:
        edge = lefts[int(UNIT_LEFT_QUANTILE * (len(lefts) - 1))]
    for cols, _ in staged:
        _reclaim_unit_head(cols, desc_col, unit_col)
        unit_words = cols[unit_col]
        if not unit_words:
            continue
        if edge is not None and normalize_unit(_words_text(unit_words)) is None:
            n = 0
            while n < len(unit_words) and unit_words[n].bbox[0] < edge - UNIT_LEFT_TOLERANCE:
                n += 1
            # a centred long unit ("м3 грунта") starts left of the edge too: the words moved
            # stop where the rest of the cell reads as a unit
            split = split_trailing_unit(_words_text(unit_words))
            if split is not None and len(split[0].split()) < n:
                n = len(split[0].split())
            has_qty = qty_col is not None and bool(cols[qty_col])
            if n and (n < len(unit_words) or not has_qty):
                cols[desc_col] = [*cols[desc_col], *unit_words[:n]]
                cols[unit_col] = unit_words = unit_words[n:]
        split = split_trailing_unit(_words_text(unit_words)) if unit_words else None
        if split is not None:
            k = len(split[0].split())
            cols[desc_col] = [*cols[desc_col], *unit_words[:k]]
            cols[unit_col] = unit_words[k:]
    return edge


# A wide unit cell ("т конструкций", "задвижка или клапан") can start left of the unit column's
# band, so its first word lands in the description cell. Words that touch the unit cell on the
# same line (gap below one character) move back when only then does the cell read as a unit.
UNIT_HEAD_MAX_GAP = 4.0
UNIT_HEAD_MAX_WORDS = 2
# "Т до 150 °С": a preposition left in the unit cell is the description's next phrase, not the
# overflow of a unit ("т конструкций"); only alternative objects ("задвижка или клапан") pass.
# Words shorter than three letters ("до", "на", "с") are rejected by length.
_UNIT_TAIL_STOPWORDS = frozenset({"или", "для", "при", "под", "над", "без"})


def _same_line(a: Word, b: Word) -> bool:
    return min(a.bbox[3], b.bbox[3]) - max(a.bbox[1], b.bbox[1]) > 0.5 * (b.bbox[3] - b.bbox[1])


def _reclaim_unit_head(cols: list[list[Word]], desc_col: int, unit_col: int) -> None:
    unit_words, desc_words = cols[unit_col], cols[desc_col]
    if not unit_words or not desc_words or normalize_unit(_words_text(unit_words)) is not None:
        return
    first = min(unit_words, key=lambda w: (w.bbox[1], w.bbox[0]))
    for k in range(1, min(UNIT_HEAD_MAX_WORDS, len(desc_words) - 1) + 1):
        head = desc_words[-k:]
        last = head[-1]
        if not _same_line(last, first) or not 0 <= first.bbox[0] - last.bbox[2] < UNIT_HEAD_MAX_GAP:
            return
        if any(head[i + 1].bbox[0] - head[i].bbox[2] >= UNIT_HEAD_MAX_GAP for i in range(k - 1)):
            return
        code, flag = normalize_unit_ex(_words_text([*head, *unit_words]))
        if code is None:
            continue
        rest = [w.text.lower().strip(".,;") for w in unit_words]
        if flag != FLAG_COUNTED and any(t in _UNIT_TAIL_STOPWORDS or len(t) < 3 for t in rest):
            return
        cols[desc_col] = desc_words[:-k]
        cols[unit_col] = [*head, *unit_words]
        return


def _staged_rows(
    staged: Staged, page_no: int, roles: dict[int, str], hint: float | None = None
) -> tuple[list[TableRow], float | None]:
    edge = _repair_unit_columns(staged, roles, hint)
    rows = [
        TableRow(
            page_no,
            tuple(
                Cell(_words_text(grp), _union([w.bbox for w in grp])) if grp else Cell("", None)
                for grp in cols
            ),
            bbox,
        )
        for cols, bbox in staged
    ]
    return rows, edge


def _borderless_rows(
    data_lines: list[list[Word]],
    bands: tuple[tuple[float, float], ...],
    page_no: int,
    roles: dict[int, str],
    hint: float | None = None,
) -> tuple[list[TableRow], float | None]:
    staged: Staged = []
    prev_bottom: float | None = None
    pitches: list[float] = []
    for ln in data_lines:
        top = min(w.bbox[1] for w in ln)
        bottom = max(w.bbox[3] for w in ln)
        if prev_bottom is not None:
            pitch = top - prev_bottom
            ref = statistics.median(pitches) if pitches else None
            if ref is not None and pitch > max(ref * BORDERLESS_END_GAP, ref + 12.0):
                break
            pitches.append(max(pitch, 0.0) + (bottom - top))
        prev_bottom = bottom
        per_col: list[list[Word]] = [[] for _ in bands]
        for w in ln:
            per_col[_band_of_word(w, bands)].append(w)
        staged.append((per_col, _union([w.bbox for w in ln])))
    return _staged_rows(staged, page_no, roles, hint)


def _borderless_table(
    words: list[Word],
    page_no: int,
    carry: Carry | None,
    verticals: Sequence[tuple[float, float, float]] = (),
) -> ExtractedTable | None:
    lines = _lines_of(words)
    if not lines:
        return None
    numbered = _numbered_table(lines, page_no, carry, verticals)
    if numbered is not None:
        return numbered
    if carry is not None and carry.mode == MODE_BORDERLESS and carry.bands:
        # continuation page: a repeated header re-maps, otherwise the carried bands apply
        legacy = _borderless_by_header(lines, words, page_no, None)
        if legacy is not None:
            return legacy
        if _starts_other_table(lines, carry):
            return None
        # a repeated column-number row ends the page header (program stamp, page number)
        again = next(
            (
                i
                for i, ln in enumerate(lines[:REPEATED_NUMBERING_SCAN_LINES])
                if _is_numbering([w.text for w in ln])
            ),
            None,
        )
        if again is not None:
            lines = lines[again + 1 :]
        rows, unit_left = _borderless_rows(
            lines, carry.bands, page_no, carry.roles, carry.unit_left
        )
        if not rows:
            return None
        return ExtractedTable(
            page_no, MODE_BORDERLESS, dict(carry.roles), rows, None,
            _union([r.bbox for r in rows]),
            replace(carry, unit_left=unit_left),
            _gate_schema(carry.schema, carry.roles, rows, carry.confidence),
            carry.confidence,
            dict(carry.header_texts),
        )  # fmt: skip
    return _borderless_by_header(lines, words, page_no, None)


# --------------------------------------------------------------------------- public API


def _has_header_vocab(words: list[Word]) -> bool:
    roles = {r for w in words if (r := header_role(w.text))}
    return is_header_roles(roles)


def _mark_cost_unit(tables: list[ExtractedTable], words: list[Word], carry: Carry | None) -> None:
    """Record, per item table, whether the money columns are printed in thousands of tenge:
    ``header`` (column captions), ``page_note`` (a standalone unit note on the page, inherited by
    the continuation of a table without a repeated header). No evidence: left empty."""
    note: bool | None = None
    for t in tables:
        if t.schema not in ("item", "quantity_statement"):
            continue
        evidence = "header" if is_thousand_unit(list(t.header_texts.values())) else ""
        if not evidence:
            if note is None:
                note = any(is_thousand_unit_note(_words_text(ln)) for ln in _lines_of(words))
            if note:
                evidence = "page_note"
            elif carry is not None and t.header is None and carry.cost_unit_evidence:
                evidence = carry.cost_unit_evidence
        t.cost_unit_evidence = evidence
        if t.carry is not None:
            t.carry = replace(t.carry, cost_unit_evidence=evidence)


def extract_page_tables(
    page: pymupdf.Page,
    page_no: int,
    carry: Carry | None = None,
    *,
    ocr_words: Sequence[Word] | None = None,
) -> list[ExtractedTable]:
    """BoQ-like tables of one page: ruled grid first, then borderless word clustering.

    ``ocr_words`` (a scanned page): the OCR word boxes replace the text layer and only the
    borderless path runs (the OCR image has no vector rulings to trust)."""
    words = list(ocr_words) if ocr_words is not None else page_words(page)
    if not words:
        return []
    if carry is None and not _has_header_vocab(words):
        return []  # cheap pre-check: skip find_tables on pages without BoQ header words
    tables: list[ExtractedTable] = []
    if ocr_words is None and page.rotation == 0:
        tables = _grid_tables(page, page_no, words, carry)
    if not tables:
        verticals = _vertical_rulings(page) if ocr_words is None and page.rotation == 0 else []
        tbl = _borderless_table(words, page_no, carry, verticals)
        tables = [tbl] if tbl else []
    _mark_cost_unit(tables, words, carry)
    _check_roles(tables)
    return tables


def extract_tables(
    pdf_path: str | Path,
    *,
    max_pages: int | None = None,
    max_seconds: float = MAX_SECONDS,
    ocr_words: Mapping[int, Sequence[Word]] | None = None,
    ocr_max_pages: int | None = None,
    ocr_page_seconds: float = OCR_PAGE_SECONDS,
) -> TablesResult:
    """All BoQ-like tables of the document. Page failures are isolated and reported.

    ``max_pages`` defaults to :func:`table_page_cap` (``QURYLYS_TABLE_MAX_PAGES``).
    ``ocr_words`` maps a scanned page number to its OCR word boxes; such pages are read from
    them, at most ``ocr_max_pages`` (default :func:`ocr_table_page_cap`) per document and
    ``ocr_page_seconds`` per page. Pages over those bounds stay in ``unread_pages``."""
    ocr_map = ocr_words or {}
    ocr_cap = ocr_table_page_cap() if ocr_max_pages is None else ocr_max_pages
    ocr_taken = 0
    cap = table_page_cap() if max_pages is None else max_pages
    result = TablesResult(page_cap=cap)
    deadline = time.monotonic() + max_seconds
    carry: Carry | None = None
    with pdf.open_pdf(pdf_path) as doc:
        result.pages_total = doc.page_count
        result.pages_skipped = max(doc.page_count - cap, 0)
        if doc.page_count > cap:  # never a silent truncation: the result is incomplete
            result.errors.append(
                f"limit_exceeded: table_page_cap: only the first {cap} of {doc.page_count} pages "
                f"were scanned for tables ({result.pages_skipped} skipped; limit {cap}, "
                f"configurable via {TABLE_PAGES_ENV})"
            )
        result.unread_pages.extend(range(cap + 1, doc.page_count + 1))
        for n in range(1, min(doc.page_count, cap) + 1):
            if time.monotonic() > deadline:
                result.errors.append(f"page {n}: limit_exceeded: table time budget exhausted")
                result.unread_pages.extend(range(n, min(doc.page_count, cap) + 1))
                break
            from_ocr = n in ocr_map
            if from_ocr and ocr_taken >= ocr_cap:
                if ocr_cap > 0:
                    # A reached cap is a limit. Disabled OCR tables (cap 0, the default) keep the
                    # legacy behaviour: the caller decides whether a skipped scan matters.
                    result.errors.append(
                        f"page {n}: limit_exceeded: ocr_table_page_cap: scanned page not read "
                        f"for tables (limit {ocr_cap}, configurable via {OCR_TABLE_PAGES_ENV})"
                    )
                result.unread_pages.append(n)
                carry = None
                continue
            t_page = time.monotonic()
            try:
                page = doc.load_page(n - 1)
                if from_ocr:
                    ocr_taken += 1
                    tables = extract_page_tables(page, n, carry, ocr_words=ocr_map[n])
                    if time.monotonic() - t_page > ocr_page_seconds:
                        raise TimeoutError(
                            f"limit_exceeded: ocr table page budget of {ocr_page_seconds}s"
                        )
                elif is_source_listing(page.get_text()):
                    result.listing_pages.append(n)
                    tables = []
                else:
                    tables = extract_page_tables(page, n, carry)
            except Exception as exc:  # per-page isolation; recorded, not swallowed
                result.errors.append(f"page {n}: {type(exc).__name__}: {exc}")
                result.unread_pages.append(n)
                if from_ocr:
                    carry = None
                continue
            if from_ocr:
                if not tables:  # nothing usable: the page keeps its 'unsupported' message
                    result.unread_pages.append(n)
                    carry = None
                    continue
                result.ocr_pages_read.append(n)
            result.pages_scanned += 1
            carry = tables[-1].carry if tables else None  # a table continues only on the next page
            result.tables.extend(tables)
    return result


def table_as_dicts(table: ExtractedTable) -> list[dict[str, Any]]:  # debugging aid
    return [
        {table.roles.get(i, f"col{i}"): c.text for i, c in enumerate(r.cells)} for r in table.rows
    ]
