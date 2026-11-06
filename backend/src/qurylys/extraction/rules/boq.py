"""BoQ rows -> structured lines (deterministic; no model, no float).

Input: ``ExtractedTable`` objects (cells with text and bbox, columns already mapped to roles by
the header). Output: ``BoqLineRecord`` with, per numeric field, the **raw string** and the
parsed ``Decimal`` side by side, plus the bbox of every source cell.

Row handling
- section rows ("Раздел 1...", "1-бөлім ...") set ``section`` of the following items;
- total rows ("Итого", "НДС 12%", "Всего с НДС", "Жиыны", "ҚҚС-пен барлығы") are kept as
  ``subtotal | total | vat | total_with_vat`` rows so validation can compare against them;
- a line split over two rows is merged and flagged: a description-only row after an item is a
  continuation (``continuation_merged``); a row with code+description and no values followed by
  a row with values only is one item (``values_on_next_row``);
- the column-number row ("1 2 3 4 5 6") and repeated headers are skipped.
"""

# ruff: noqa: RUF001, RUF002

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

from qurylys.document_processing.tables.extract import BBox, ExtractedTable, TableRow
from qurylys.document_processing.tables.numbers import (
    NUMERIC_PRECISION,
    fits_numeric,
    in_numeric_range,
    parse_number,
)
from qurylys.document_processing.tables.units import normalize_unit
from qurylys.document_processing.tables.vocab import (
    classify_label,
    header_role,
    is_header_roles,
    is_section_label,
)

ROW_KINDS = ("item", "section", "subtotal", "total", "vat", "total_with_vat")
_TOTAL_START = re.compile(
    r"^\s*(?:в\s+том\s+числе|итого|всего|жиыны|барлығы|жалпы|ндс|ққс|без\s+ндс|с\s+ндс)",
    re.IGNORECASE,
)
_COL_NUMBERS = re.compile(r"^\d{1,2}$")
_NUMERIC_ROLES = ("quantity", "unit_price", "line_total")
# Table schemas whose rows become BoQ lines; resource statements, cost summaries and the like
# have a different shape and are never forced into quantity / unit_price / line_total.
LINE_SCHEMAS = ("item", "quantity_statement")
# A quantity cell with more words than this, containing letters and no parseable number, is
# running text (a misaligned description), not a quantity.
QTY_TEXT_MAX_WORDS = 3


def _is_text_quantity(text: str) -> bool:
    return (
        len(text.split()) > QTY_TEXT_MAX_WORDS
        and any(ch.isalpha() for ch in text)
        and parse_number(text).value is None
    )


@dataclass(frozen=True)
class CellRef:
    text: str
    bbox: BBox | None
    page_no: int


@dataclass(frozen=True)
class BoqLineRecord:
    row_index: int
    row_kind: str
    page_no: int
    table_mode: str
    item_code: str | None
    description: str | None
    unit_raw: str | None
    unit_normalized: str | None
    quantity: Decimal | None
    unit_price: Decimal | None
    line_total: Decimal | None
    quantity_raw: str | None
    unit_price_raw: str | None
    line_total_raw: str | None
    section: str | None
    flags: tuple[str, ...]
    row_bbox: BBox
    cells: dict[str, CellRef]
    method: str = "rule"

    def cells_json(self) -> dict[str, Any]:
        return {
            role: {"text": c.text, "bbox": list(c.bbox) if c.bbox else None, "page_no": c.page_no}
            for role, c in self.cells.items()
        }


def _union(a: BBox | None, b: BBox | None) -> BBox | None:
    if a is None or b is None:
        return a or b
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


@dataclass
class _Draft:
    page_no: int
    mode: str
    texts: dict[str, str]
    cells: dict[str, CellRef]
    bbox: BBox
    flags: list[str] = field(default_factory=list)
    schema_flags: tuple[str, ...] = ()
    code_from_row_no: bool = False

    def absorb(self, other: _Draft, *, join_description: bool) -> None:
        for role, text in other.texts.items():
            if not text:
                continue
            mine = self.texts.get(role, "")
            self.texts[role] = (
                f"{mine} {text}".strip()
                if role == "description" and join_description
                else (mine or text)
            )
        for role, ref in other.cells.items():
            cur = self.cells.get(role)
            self.cells[role] = (
                CellRef(cur.text or ref.text, _union(cur.bbox, ref.bbox), cur.page_no)
                if cur
                else ref
            )
        self.bbox = _union(self.bbox, other.bbox) or self.bbox


def _draft(
    row: TableRow, roles: dict[int, str], mode: str, schema_flags: tuple[str, ...] = ()
) -> _Draft:
    texts: dict[str, str] = {
        r: "" for r in ("row_no", "code", "description", "unit", *_NUMERIC_ROLES)
    }
    cells: dict[str, CellRef] = {}
    for idx, role in roles.items():
        if idx >= len(row.cells):
            continue
        c = row.cells[idx]
        texts[role] = " ".join(c.text.split())
        cells[role] = CellRef(texts[role], c.bbox, row.page_no)
    from_row_no = False
    if "code" not in roles.values():  # no printed-code column: the row number stands in, flagged
        for idx, role in roles.items():
            if role == "row_no" and idx < len(row.cells):
                texts["code"] = texts["row_no"]
                cells["code"] = cells["row_no"]
                from_row_no = bool(texts["code"])
    return _Draft(row.page_no, mode, texts, cells, row.bbox, [], schema_flags, from_row_no)


def _label(d: _Draft) -> str:
    return " ".join(t for t in (d.texts["code"], d.texts["description"], d.texts["unit"]) if t)


def _has_values(d: _Draft) -> bool:
    return any(d.texts[r] for r in _NUMERIC_ROLES) or bool(d.texts["unit"])


def _is_column_number_row(d: _Draft, row: TableRow) -> bool:
    vals = [c.text.strip() for c in row.cells if c.text.strip()]
    if len(vals) < 3 or not all(_COL_NUMBERS.match(v) for v in vals):
        return False
    nums = [int(v) for v in vals]
    return nums == list(range(nums[0], nums[0] + len(nums))) and nums[0] <= 1


def _is_repeated_header(row: TableRow) -> bool:
    roles = {r for c in row.cells if c.text and (r := header_role(c.text))}
    return is_header_roles(roles)


class _Builder:
    def __init__(self) -> None:
        self.records: list[BoqLineRecord] = []
        self.section: str | None = None
        self.pending: _Draft | None = None
        self.last_item: _Draft | None = None  # draft of the last emitted item (mergeable)
        self.last_was_item = False

    # -- emit ----------------------------------------------------------------------------
    def _emit(self, d: _Draft, kind: str) -> None:
        t = d.texts
        flags = list(d.flags)
        parsed: dict[str, Decimal | None] = {}
        for role in _NUMERIC_ROLES:
            raw = t.get(role, "")
            p = parse_number(raw)
            value = p.value
            if p.multi_value:
                flags += [f"unparseable:{role}", "multi_value_cell", f"multi_value_cell:{role}"]
            elif value is not None and not in_numeric_range(value, *NUMERIC_PRECISION[role]):
                # never clamped or rounded: the cell is rejected, the raw text is kept
                value = None
                flags += [
                    f"unparseable:{role}",
                    "numeric_out_of_range",
                    f"numeric_out_of_range:{role}",
                ]
            elif not p.empty and value is None:
                flags.append(f"unparseable:{role}")
            elif value is not None and not fits_numeric(value, *NUMERIC_PRECISION[role]):
                # more fractional digits than the column keeps: the database rounds; the exact
                # digits stay in the *_raw field
                flags.append(f"numeric_scale_rounded:{role}")
            parsed[role] = value
            if p.ambiguous and value is not None:
                flags.append(f"ambiguous:{role}")
        if kind == "item" and not t["code"]:
            flags.append("missing_code")
        if kind == "item" and d.code_from_row_no:
            flags.append("code_is_row_number")
        flags += d.schema_flags
        unit_raw = t["unit"] or None
        rec = BoqLineRecord(
            row_index=len(self.records),
            row_kind=kind,
            page_no=d.page_no,
            table_mode=d.mode,
            item_code=t["code"] or None if kind == "item" else None,
            description=(t["description"] or None) if kind == "item" else (_label(d) or None),
            unit_raw=unit_raw if kind == "item" else None,
            unit_normalized=normalize_unit(unit_raw) if kind == "item" else None,
            quantity=parsed["quantity"],
            unit_price=parsed["unit_price"],
            line_total=parsed["line_total"],
            quantity_raw=t["quantity"] or None,
            unit_price_raw=t["unit_price"] or None,
            line_total_raw=t["line_total"] or None,
            section=self.section if kind in ("item", "subtotal") else None,
            flags=tuple(dict.fromkeys(flags)),
            row_bbox=d.bbox,
            cells=dict(d.cells),
        )
        self.records.append(rec)
        if kind == "item":
            self.last_item = d
        else:
            self.last_item = None

    def _rebuild_last_item(self) -> None:
        """Re-emit the merged item in place of the last record (same row_index)."""
        assert self.last_item is not None
        self.records.pop()
        self._emit(self.last_item, "item")

    def _flush_pending(self) -> None:
        if self.pending is not None:
            d, self.pending = self.pending, None
            self._emit(d, "item")
            self.last_was_item = True

    # -- rows ----------------------------------------------------------------------------
    def row(
        self,
        row: TableRow,
        roles: dict[int, str],
        mode: str,
        schema_flags: tuple[str, ...] = (),
    ) -> None:
        if not any(c.text.strip() for c in row.cells):
            return
        if _is_repeated_header(row):
            return
        d = _draft(row, roles, mode, schema_flags)
        if _is_column_number_row(d, row):
            return
        if (
            _is_text_quantity(d.texts["quantity"])
            and parse_number(d.texts["unit_price"]).value is None
            and parse_number(d.texts["line_total"]).value is None
        ):
            # prose in the quantity column and no money: not a BoQ row, never an item
            self._flush_pending()
            return
        no_qty_price = not d.texts["quantity"] and not d.texts["unit_price"]

        if self.pending is not None:
            if not d.texts["code"] and not d.texts["description"] and _has_values(d):
                self.pending.absorb(d, join_description=False)
                self.pending.flags.append("values_on_next_row")
                p, self.pending = self.pending, None
                self._emit(p, "item")
                self.last_was_item = True
                return
            self._flush_pending()

        label = _label(d)
        if no_qty_price and label and _TOTAL_START.match(label):
            kind = classify_label(label)
            if kind:
                self._set_total_value(d)
                self._emit(d, kind)
                self.last_was_item = False
                return
        if no_qty_price and not d.texts["line_total"] and not d.texts["unit"]:
            if is_section_label(label) or (not d.texts["code"] and not self.last_was_item):
                self.section = label
                self._emit(d, "section")
                self.last_was_item = False
                return
            if not d.texts["code"] and d.texts["description"] and self.last_item is not None:
                self.last_item.absorb(d, join_description=True)
                self.last_item.flags.append("continuation_merged")
                self._rebuild_last_item()
                return
            if d.texts["code"] and d.texts["description"]:
                self.pending = d
                return
            if label:
                self.section = label
                self._emit(d, "section")
                self.last_was_item = False
            return
        self._emit(d, "item")
        self.last_was_item = True

    def _set_total_value(self, d: _Draft) -> None:
        """Totals may sit in any right-hand cell of a merged row: take the rightmost number."""
        if d.texts["line_total"] and parse_number(d.texts["line_total"]).value is not None:
            return
        for role in ("unit_price", "quantity", "unit"):
            if d.texts[role] and parse_number(d.texts[role]).value is not None:
                d.texts["line_total"] = d.texts[role]
                d.cells["line_total"] = d.cells.get(role, d.cells.get("line_total"))  # type: ignore[assignment]
                return

    def finish(self) -> None:
        self._flush_pending()


def build_boq_lines(tables: Sequence[ExtractedTable]) -> list[BoqLineRecord]:
    """Structured BoQ lines from the extracted tables, in document order."""
    b = _Builder()
    for table in tables:
        if table.schema not in LINE_SCHEMAS:
            continue
        b.last_was_item = False
        schema_flags = (f"table_schema:{table.schema}", f"column_confidence:{table.confidence:.2f}")
        for row in table.rows:
            b.row(row, table.roles, table.mode, schema_flags)
        b.finish()
    return b.records


BOQ_LINES_SKIPPED_NOTE = "boq_lines_skipped_for_doc_type"
# For an unclassified document a table must have mapped at least this share of its header columns.
UNKNOWN_DOC_MIN_CONFIDENCE = 0.5
_CONF_FLAG = re.compile(r"^column_confidence:(\d+(?:\.\d+)?)$")


def _line_confidence(rec: BoqLineRecord) -> float:
    for f in rec.flags:
        if m := _CONF_FLAG.match(f):
            return float(m.group(1))
    return 0.0


def lines_for_doc_type(
    lines: Sequence[BoqLineRecord], doc_type: str
) -> tuple[tuple[BoqLineRecord, ...], str | None]:
    """Product rule: BoQ lines are persisted for ``boq`` documents; for ``unknown`` only from
    ``item`` tables with column confidence >= UNKNOWN_DOC_MIN_CONFIDENCE; never for
    ``contract`` / ``other`` (annex tables of a contract are not a BoQ). Returns the lines to
    persist and a stage note (not an error) when something was dropped."""
    if doc_type == "boq":
        return tuple(lines), None
    if doc_type == "unknown":
        kept = tuple(
            ln
            for ln in lines
            if "table_schema:item" in ln.flags
            and _line_confidence(ln) >= UNKNOWN_DOC_MIN_CONFIDENCE
        )
    else:
        kept = ()
    if len(kept) == len(lines):
        return kept, None
    return kept, f"{BOQ_LINES_SKIPPED_NOTE}: doc_type={doc_type}, {len(lines) - len(kept)} row(s)"


def reject_out_of_range(rec: BoqLineRecord) -> BoqLineRecord:
    """Last line of defence before a ``boq_line`` insert: any numeric the column cannot store
    (non-finite or too many integer digits for its NUMERIC precision) becomes ``None`` with the
    ``numeric_out_of_range`` flags; the raw text is untouched. Returns ``rec`` itself when every
    value fits."""
    bad = [
        role
        for role in _NUMERIC_ROLES
        if (v := getattr(rec, role)) is not None
        and not in_numeric_range(v, *NUMERIC_PRECISION[role])
    ]
    if not bad:
        return rec
    extra = ["numeric_out_of_range"]
    for role in bad:
        extra += [f"unparseable:{role}", f"numeric_out_of_range:{role}"]
    changes: dict[str, Any] = {role: None for role in bad}
    changes["flags"] = tuple(dict.fromkeys((*rec.flags, *extra)))
    return replace(rec, **changes)


def numeric_range_note(lines: Sequence[BoqLineRecord]) -> str | None:
    """Stage-error text for rejected out-of-range cells (None when there are none)."""
    cells = {role: 0 for role in _NUMERIC_ROLES}
    rows = 0
    for ln in lines:
        hit = False
        for role in _NUMERIC_ROLES:
            if f"numeric_out_of_range:{role}" in ln.flags:
                cells[role] += 1
                hit = True
        rows += hit
    total = sum(cells.values())
    if not total:
        return None
    detail = ", ".join(f"{r}={n}" for r, n in cells.items() if n)
    return (
        f"numeric_out_of_range: {total} cell(s) in {rows} row(s) exceed the stored precision "
        f"({detail}); values rejected, raw text kept, other rows unaffected"
    )
