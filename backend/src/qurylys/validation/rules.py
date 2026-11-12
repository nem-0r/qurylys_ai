# ruff: noqa: RUF001
"""Pure rule evaluation: inputs (``BoqDoc``/``ContractDoc``) -> ``FindingDraft`` list.

Rule groups (``boq``, ``contract``, ``compare``) are isolated: an exception in one becomes a
``rule_error`` finding and the group is reported in ``EvalResult.failed_groups`` (BP-05 F3);
the other groups still report."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Callable, Sequence
from decimal import ROUND_HALF_UP, Decimal
from functools import partial
from typing import Any

from qurylys.core.textnorm import FLAG_FUZZY
from qurylys.extraction.rules.contract import (
    AMOUNT_WORDS_MISMATCH,
    AMOUNT_WORDS_VALUE_PREFIX,
    homoglyph_candidate,
)
from qurylys.extraction.rules.units import normalize_unit
from qurylys.validation import vat as vat_mod
from qurylys.validation.arithmetic import (
    PrecisionTolerance,
    check_line,
    check_sum,
    exact_difference,
    exact_product,
    exact_sum,
    line_precision_tolerance,
)
from qurylys.validation.config import ValidationConfig
from qurylys.validation.messages import field_label_ru, render
from qurylys.validation.model import (
    BoqDoc,
    ContractDoc,
    EvalResult,
    Evidence,
    FindingDraft,
    LineIn,
)
from qurylys.validation.money import dec_str, fmt_ru, quant2

REQUIRED_FIELDS = ("description", "unit", "quantity", "unit_price", "line_total")
_FIELD_RU = {
    "description": "наименование",
    "unit": "единица измерения",
    "quantity": "количество",
    "unit_price": "цена",
    "line_total": "сумма",
}
_RAW_ATTR = {
    "quantity": "quantity_raw",
    "unit_price": "unit_price_raw",
    "line_total": "line_total_raw",
}
_BASIS_RU = {
    "computed_sum": "сумма позиций",
    "stated_total": "итог ведомости",
    "total_with_vat": "итог ведомости с НДС",
}


# --------------------------------------------------------------------------- evidence


def _ev(
    doc: BoqDoc | ContractDoc, page_no: int, bbox: Any, label: str, text: str | None
) -> Evidence:
    dims = doc.page_dims.get(page_no) if isinstance(doc, BoqDoc) else None
    return {
        "document_id": str(doc.document_id),
        "page_no": page_no,
        "bbox": [float(x) for x in bbox],
        "label": label,
        "text": text,
        "page_width": dims[0] if dims else None,
        "page_height": dims[1] if dims else None,
    }


def _line_evidence(doc: BoqDoc, line: LineIn, roles: Sequence[str]) -> list[Evidence]:
    out: list[Evidence] = []
    for role in roles:
        cell = line.cells.get(role)
        if cell and cell.get("bbox"):
            out.append(_ev(doc, int(cell["page_no"]), cell["bbox"], role, cell.get("text")))
    if not out:
        out.append(_ev(doc, line.page_no, line.row_bbox, "row", line.description))
    return out


def _line_ids(*lines: LineIn) -> tuple[Any, ...]:
    return tuple(ln.boq_line_id for ln in lines if ln.boq_line_id is not None)


# --------------------------------------------------------------------------- BoQ rules


SUBLINE_FLAG = "resource_subline"
COST_FLAG = "cost_component"
COST_ADDITIVE_FLAG = "cost_additive"
UNIT_SUSPECT_FLAG = "unit_column_suspect"
THOUSAND_FLAG = "cost_unit:thousand"
_THOUSAND = Decimal(1000)


def _items(doc: BoqDoc) -> list[LineIn]:
    return [ln for ln in doc.lines if ln.row_kind == "item"]


def _priced_items(doc: BoqDoc) -> list[LineIn]:
    """Items that carry their own price. Resource components (1.1, 1.1.1 under item 1) break the
    parent's cost down instead of adding to it, so they never take part in missing-value,
    line-arithmetic, duplicate or sum rules."""
    return [ln for ln in _items(doc) if SUBLINE_FLAG not in ln.flags]


def _counts_in_sums(ln: LineIn) -> bool:
    """Whether an item's total takes part in item-sum / section-subtotal / contract comparison.

    Cost-structure rows (labour, machines, materials, "of which", direct-cost subtotals) break
    a position's cost down: its total already contains them, so adding them double counts.
    Overheads and profit (``cost_additive``) are added on top of the direct costs and are part
    of the section total, so they stay in the sums."""
    if SUBLINE_FLAG in ln.flags:
        return False
    return COST_FLAG not in ln.flags or COST_ADDITIVE_FLAG in ln.flags


def _summable_items(doc: BoqDoc) -> list[LineIn]:
    return [ln for ln in _items(doc) if _counts_in_sums(ln)]


def _text_only(ln: LineIn) -> bool:
    """A row with a code / description but no unit, quantity, price or total at all: wrapped
    text, a coefficient or a note that the table reader kept as an item, not a priced position
    with missing values."""
    return not any(
        (getattr(ln, a) or "").strip()
        for a in ("unit_raw", "quantity_raw", "unit_price_raw", "line_total_raw")
    )


def _has_thousand_evidence(ln: LineIn) -> bool:
    return any(f.startswith(THOUSAND_FLAG) for f in ln.flags)


def _tolerance(
    ln: LineIn,
    q: Decimal,
    p: Decimal,
    t: Decimal,
    cfg: ValidationConfig,
    *,
    total_scale: int = 1,
    price_scale: int = 1,
) -> PrecisionTolerance:
    if not cfg.precision_aware:
        zero = Decimal(0)
        scale = Decimal(max(total_scale, price_scale))
        allowed = exact_product(cfg.line_tolerance, scale)
        return PrecisionTolerance(allowed, cfg.line_tolerance, None, None, None, zero, zero, zero)
    return line_precision_tolerance(
        quantity=q,
        unit_price=p,
        line_total=t,
        quantity_raw=ln.quantity_raw,
        unit_price_raw=ln.unit_price_raw,
        line_total_raw=ln.line_total_raw,
        configured=cfg.line_tolerance,
        total_scale=total_scale,
        price_scale=price_scale,
    )


_PLAIN_DECIMAL = re.compile(r"[-−–]?\d+(?:[.,]\d+)?")


def unrounded(ln: LineIn, role: str, stored: Decimal | None) -> Decimal | None:
    """The cell's printed value when the database rounded it to the column scale (flag
    ``numeric_scale_rounded:<role>``, e.g. quantity "0,0004805" stored as 0.000481), else
    ``stored``. The printed digits are used only if they round back to the stored value."""
    raw = getattr(ln, f"{role}_raw")
    if stored is None or raw is None or f"numeric_scale_rounded:{role}" not in ln.flags:
        return stored
    s = re.sub(r"[\s\u00a0\u202f]", "", raw)
    if not _PLAIN_DECIMAL.fullmatch(s):
        return stored
    exact = Decimal(s.replace(",", ".").replace("−", "-").replace("–", "-"))
    places = stored.as_tuple().exponent
    if not isinstance(places, int):
        return stored
    # PostgreSQL NUMERIC rounds half away from zero
    if exact.quantize(Decimal(1).scaleb(places), ROUND_HALF_UP) != stored:
        return stored
    return exact


def _line_arithmetic(
    doc: BoqDoc, ln: LineIn, cfg: ValidationConfig, base: dict[str, Any]
) -> FindingDraft | None:
    q = unrounded(ln, "quantity", ln.quantity)
    p = unrounded(ln, "unit_price", ln.unit_price)
    t = ln.line_total
    if q is None or p is None or t is None:
        return None
    did = doc.document_id
    tol = _tolerance(ln, q, p, t, cfg)
    chk = check_line(q, p, t, tol.allowed)
    if chk.within_tolerance:
        return None
    category, severity, key = "arithmetic_mismatch", "error", "boq.line_arithmetic"
    scale_note: dict[str, Any] = {}
    evidence = _has_thousand_evidence(ln)
    # Stored values are never rescaled; only the comparison is made scale-aware. Without
    # cost-unit evidence a x1000 match is only a hint in the details: severity is unchanged.
    for name, total_scale, price_scale in (
        ("total_in_thousands", 1000, 1),
        ("price_in_thousands", 1, 1000),
    ):
        alt = _tolerance(ln, q, p, t, cfg, total_scale=total_scale, price_scale=price_scale)
        computed = exact_product(chk.computed, _THOUSAND) if "price" in name else chk.computed
        stated = exact_product(t, _THOUSAND) if "total" in name else t
        if exact_difference(computed, stated).copy_abs() <= alt.allowed:
            if evidence:
                category, severity, key = (
                    "requires_review",
                    "warning",
                    "boq.line_arithmetic_thousand",
                )
                scale_note = {"scale_reading": name, "scale_factor": 1000}
            else:
                scale_note = {"scale_hint": name, "scale_factor": 1000, "scale_evidence": False}
            break
    expl = render(
        key,
        **base,
        quantity=fmt_ru(q),
        unit_price=fmt_ru(p),
        computed=fmt_ru(chk.computed),
        stated=fmt_ru(t),
        difference=fmt_ru(chk.difference),
        tolerance=fmt_ru(tol.allowed),
        basis=_tolerance_basis(tol),
    )
    return FindingDraft(
        "boq.line_arithmetic.v1",
        f"boq.line_arithmetic:{did}:{ln.row_index}",
        category,
        severity,
        expl,
        did,
        expected=chk.computed,
        actual=t,
        details={
            "quantity": dec_str(q),
            "unit_price": dec_str(p),
            "computed": dec_str(chk.computed),
            "stated": dec_str(t),
            "difference": dec_str(chk.difference),
            "tolerance": dec_str(tol.allowed),
            "tolerance_parts": {
                "configured": dec_str(tol.configured),
                "total_rounding": dec_str(tol.total_term),
                "unit_price_rounding": dec_str(tol.price_term),
                "quantity_rounding": dec_str(tol.quantity_term),
                "printed_places": {
                    "line_total": tol.total_places,
                    "unit_price": tol.price_places,
                    "quantity": tol.quantity_places,
                },
            },
            **scale_note,
        },
        affected_fields=("quantity", "unit_price", "line_total"),
        affected_lines=(ln.row_index,),
        evidence=tuple(_line_evidence(doc, ln, ["quantity", "unit_price", "line_total"])),
        line_ids=_line_ids(ln),
    )


def _tolerance_basis(tol: PrecisionTolerance) -> str:
    if tol.allowed == tol.configured:
        return f"настроенный допуск {fmt_ru(tol.configured)}"
    return (
        f"округление печатных значений: сумма {fmt_ru(tol.total_term)} + цена "
        f"{fmt_ru(tol.price_term)} + количество {fmt_ru(tol.quantity_term)}"
    )


def _boq_line_findings(doc: BoqDoc, cfg: ValidationConfig) -> list[FindingDraft]:
    out: list[FindingDraft] = []
    did = doc.document_id
    no_column: dict[str, list[int]] = {}
    for ln in _items(doc):
        base: dict[str, Any] = {"row": ln.row_index, "code": ln.code}
        bad_fields: set[str] = set()
        for role, attr in _RAW_ATTR.items():
            raw = getattr(ln, attr)
            if f"unparseable:{role}" in ln.flags:
                bad_fields.add(role)
                out.append(
                    FindingDraft(
                        "boq.unparseable_number.v1",
                        f"boq.unparseable_number:{did}:{ln.row_index}:{role}",
                        "unsupported_value",
                        "warning",
                        render("boq.unparseable_number", **base, raw=raw, field=_FIELD_RU[role]),
                        did,
                        details={"field": role, "raw": raw},
                        affected_fields=(role,),
                        affected_lines=(ln.row_index,),
                        evidence=tuple(_line_evidence(doc, ln, [role])),
                        line_ids=_line_ids(ln),
                    )
                )
            if f"ambiguous:{role}" in ln.flags:
                out.append(
                    FindingDraft(
                        "boq.number_ambiguous.v1",
                        f"boq.number_ambiguous:{did}:{ln.row_index}:{role}",
                        "requires_review",
                        "warning",
                        render("boq.number_ambiguous", **base, raw=raw, field=_FIELD_RU[role]),
                        did,
                        details={"field": role, "raw": raw},
                        affected_fields=(role,),
                        affected_lines=(ln.row_index,),
                        evidence=tuple(_line_evidence(doc, ln, [role])),
                        line_ids=_line_ids(ln),
                    )
                )
        missing = [
            f
            for f in REQUIRED_FIELDS
            if f not in bad_fields
            and not (getattr(ln, _RAW_ATTR.get(f, f if f != "unit" else "unit_raw")) or "").strip()
        ]
        absent = [f for f in missing if ln.cells and f not in ln.cells]
        if absent:
            # the line's table has no such column (a quantity statement without prices): not a
            # value missing from this line; reported once per document below
            for f in absent:
                no_column.setdefault(f, []).append(ln.row_index)
            missing = [f for f in missing if f not in absent]
        is_cost = COST_FLAG in ln.flags  # a cost-structure row, not a work item
        if missing and SUBLINE_FLAG not in ln.flags and not is_cost and not _text_only(ln):
            out.append(
                FindingDraft(
                    "boq.missing_value.v1",
                    f"boq.missing_value:{did}:{ln.row_index}",
                    "missing",
                    "warning",
                    render(
                        "boq.missing_value", **base, fields=", ".join(_FIELD_RU[f] for f in missing)
                    ),
                    did,
                    details={"missing": missing},
                    affected_fields=tuple(missing),
                    affected_lines=(ln.row_index,),
                    evidence=tuple(_line_evidence(doc, ln, ["code", "description"])),
                    line_ids=_line_ids(ln),
                )
            )
        q, p = ln.quantity, ln.unit_price
        if SUBLINE_FLAG not in ln.flags and not is_cost:
            arith = _line_arithmetic(doc, ln, cfg, base)
            if arith is not None:
                out.append(arith)
        for fname, val in (("quantity", q), ("unit_price", p)):
            if val is not None and val <= 0:
                out.append(
                    FindingDraft(
                        "boq.nonpositive.v1",
                        f"boq.nonpositive:{did}:{ln.row_index}:{fname}",
                        "document_inconsistency",
                        "warning",
                        render(
                            "boq.nonpositive", **base, field=_FIELD_RU[fname], value=fmt_ru(val)
                        ),
                        did,
                        actual=val,
                        details={"field": fname, "value": dec_str(val)},
                        affected_fields=(fname,),
                        affected_lines=(ln.row_index,),
                        evidence=tuple(_line_evidence(doc, ln, [fname])),
                        line_ids=_line_ids(ln),
                    )
                )
        # lines stored by an older extraction carry no normalized unit: re-read the raw text
        if (
            ln.unit_raw
            and not is_cost
            and UNIT_SUSPECT_FLAG not in ln.flags  # a currency word, not a unit
            and ln.unit_normalized is None
            and normalize_unit(ln.unit_raw) is None
        ):
            out.append(
                FindingDraft(
                    "boq.unknown_unit.v1",
                    f"boq.unknown_unit:{did}:{ln.row_index}",
                    "unsupported_value",
                    "info",
                    render("boq.unknown_unit", **base, unit=ln.unit_raw),
                    did,
                    details={"unit_raw": ln.unit_raw},
                    affected_fields=("unit",),
                    affected_lines=(ln.row_index,),
                    evidence=tuple(_line_evidence(doc, ln, ["unit"])),
                    line_ids=_line_ids(ln),
                )
            )
    if no_column:
        fields = [f for f in REQUIRED_FIELDS if f in no_column]
        rows = sorted({r for f in fields for r in no_column[f]})
        out.append(
            FindingDraft(
                "boq.missing_value.v1",
                f"boq.missing_value:{did}:no_column",
                "missing",
                "info",
                render(
                    "boq.missing_column",
                    fields=", ".join(_FIELD_RU[f] for f in fields),
                    count=len(rows),
                ),
                did,
                details={"missing_columns": fields, "rows": len(rows)},
                affected_fields=tuple(fields),
            )
        )
    return out


def _norm_description(text: str | None) -> str:
    return " ".join((text or "").casefold().split())


_BLOCK_CLOSING_KINDS = frozenset({"total", "subtotal", "total_with_vat"})


def _row_number(ln: LineIn) -> int | None:
    """The printed running number of an item row (the '№ п/п' cell), if it is a plain integer."""
    if ln.row_kind != "item":
        return None
    cell = ln.cells.get("row_no")
    text = (cell.get("text") if isinstance(cell, dict) else None) or ""
    text = text.strip().rstrip(".")
    return int(text) if text.isdigit() and len(text) <= 5 else None


def _copied(group: list[LineIn], items: list[LineIn], pos: dict[int, int]) -> list[LineIn]:
    """The members of an identical-row group that look copied rather than reused.

    Estimates legitimately repeat one installation norm before each different piece of
    equipment ("mount a panel" + panel A, "mount a panel" + panel B), so an identical row alone
    is not a double count. A row printed twice sits right after its twin, and a copied block
    keeps its neighbours: the same item follows (or precedes) both copies."""

    def sig(i: int) -> tuple[object, ...] | None:
        if not 0 <= i < len(items):
            return None
        ln = items[i]
        return (ln.item_code, ln.quantity, ln.line_total)

    keep: list[LineIn] = []
    for ln in group:
        i = pos[id(ln)]
        for other in group:
            j = pos[id(other)]
            if other is ln:
                continue
            if (
                abs(i - j) == 1
                or (sig(i + 1) is not None and sig(i + 1) == sig(j + 1))
                or (sig(i - 1) is not None and sig(i - 1) == sig(j - 1))
            ):
                keep.append(ln)
                break
    return keep


def _duplicate_codes(doc: BoqDoc) -> list[FindingDraft]:
    """A position printed twice: the same code, description, quantity, price and cost in the
    same section, so the cost may be counted twice. A code that recurs with other volumes is
    normal in estimates (a normative work or a resource used again, a repeated sub-estimate)
    and is not reported. A code that is only the row number (``code_is_row_number``) and
    resource components are not codes at all. Rows carry no table id, so the section stands
    for the table, and a total row closes the block: one file often holds several local
    estimates, each ending in its own total, and sister estimates repeat whole positions."""
    groups: dict[tuple[object, ...], list[LineIn]] = defaultdict(list)
    block = 0
    last_no: int | None = None
    block_of: dict[int, int] = {}
    for ln in doc.lines:
        if ln.row_kind in _BLOCK_CLOSING_KINDS:
            block += 1
            last_no = None
        no = _row_number(ln)
        if no is not None:
            if last_no is not None and no < last_no:
                block += 1  # the numbering restarts: the next estimate in the same file
            last_no = no
        block_of[id(ln)] = block
    priced = _priced_items(doc)
    pos = {id(ln): i for i, ln in enumerate(priced)}
    for ln in priced:
        if not ln.item_code or "code_is_row_number" in ln.flags:
            continue
        if ln.quantity is None or ln.line_total is None:
            continue  # without its values a row cannot be shown to be the same position
        key = (
            ln.item_code,
            _norm_description(ln.description),
            ln.section or "",
            block_of.get(id(ln), 0),
            ln.quantity,
            ln.unit_price,
            ln.line_total,
        )
        groups[key].append(ln)
    out: list[FindingDraft] = []
    for (code, *_rest), group in groups.items():
        lines = _copied(group, priced, pos) if len(group) > 1 else []
        if len(lines) > 1:
            rows = ", ".join(str(ln.row_index) for ln in lines)
            out.append(
                FindingDraft(
                    "boq.duplicate_code.v1",
                    f"boq.duplicate_code:{doc.document_id}:{lines[0].row_index}",
                    "document_inconsistency",
                    "warning",
                    render("boq.duplicate_code", code=code, rows=rows),
                    doc.document_id,
                    details={"code": code, "rows": [ln.row_index for ln in lines]},
                    affected_fields=("item_code",),
                    affected_lines=tuple(ln.row_index for ln in lines),
                    evidence=tuple(e for ln in lines for e in _line_evidence(doc, ln, ["code"])),
                    line_ids=_line_ids(*lines),
                )
            )
    return out


def _sums(doc: BoqDoc, cfg: ValidationConfig) -> list[FindingDraft]:
    out: list[FindingDraft] = []
    did = doc.document_id
    items = _summable_items(doc)
    totals = [ln for ln in doc.lines if ln.row_kind == "total" and ln.line_total is not None]
    unknown = [ln.row_index for ln in items if ln.line_total is None]
    if len({ln.line_total for ln in totals}) > 1:
        # Several different grand totals (one file holding several estimates, or a total per
        # part): the document-wide item sum has no single total to be checked against.
        rows = [ln.row_index for ln in totals]
        out.append(
            FindingDraft(
                "boq.sum_skipped.v1",
                f"boq.sum_skipped:{did}",
                "missing",
                "info",
                render("boq.sum_skipped_totals", rows=", ".join(map(str, rows))),
                did,
                details={"reason": "multiple_totals", "total_rows": rows},
                affected_lines=tuple(rows),
            )
        )
    elif totals and not unknown:
        total = totals[0]
        assert total.line_total is not None
        parts = [ln.line_total for ln in items if ln.line_total is not None]
        chk = check_sum(parts, total.line_total, cfg.line_tolerance)
        if not chk.within_tolerance:
            allowed = exact_product(cfg.line_tolerance, Decimal(max(1, len(parts))))
            out.append(
                FindingDraft(
                    "boq.sum_total.v1",
                    f"boq.sum_total:{did}",
                    "arithmetic_mismatch",
                    "error",
                    render(
                        "boq.sum_total",
                        computed=fmt_ru(chk.computed),
                        stated=fmt_ru(total.line_total),
                        difference=fmt_ru(chk.difference),
                        tolerance=fmt_ru(allowed),
                    ),
                    did,
                    expected=chk.computed,
                    actual=total.line_total,
                    details={
                        "computed": dec_str(chk.computed),
                        "stated": dec_str(total.line_total),
                        "difference": dec_str(chk.difference),
                        "lines": len(parts),
                        "tolerance": dec_str(allowed),
                    },
                    affected_fields=("line_total",),
                    affected_lines=(total.row_index,),
                    evidence=tuple(_line_evidence(doc, total, ["line_total"])),
                    line_ids=_line_ids(total),
                )
            )
    elif not totals:
        priced = [ln.line_total for ln in items if ln.line_total is not None]
        known = exact_sum(priced)
        # A quantity-only statement has no costs at all: "sum 0,00" would read as a real sum.
        message = (
            render("boq.total_missing", computed=fmt_ru(known))
            if priced
            else render("boq.total_missing_unpriced")
        )
        out.append(
            FindingDraft(
                "boq.total_missing.v1",
                f"boq.total_missing:{did}",
                "missing",
                "info",
                message,
                did,
                actual=known if priced else None,
                details={"computed_sum": dec_str(known), "priced_items": len(priced)},
            )
        )
    else:
        out.append(
            FindingDraft(
                "boq.sum_skipped.v1",
                f"boq.sum_skipped:{did}",
                "missing",
                "info",
                render("boq.sum_skipped", rows=", ".join(map(str, unknown))),
                did,
                details={"rows": unknown},
                affected_lines=tuple(unknown),
            )
        )

    # Section subtotals: running sum since the last section or subtotal row.
    run: list[Decimal] = []
    incomplete = False
    for ln in doc.lines:
        if ln.row_kind == "item":
            if not _counts_in_sums(ln):
                continue
            if ln.line_total is None:
                incomplete = True
            else:
                run.append(ln.line_total)
        elif ln.row_kind == "section":
            run, incomplete = [], False
        elif ln.row_kind == "subtotal":
            # an empty run is a repeated subtotal (or one after a page of resources only):
            # there is nothing to add up, so a computed 0 says nothing about the document
            if ln.line_total is not None and run and not incomplete:
                chk = check_sum(run, ln.line_total, cfg.line_tolerance)
                if not chk.within_tolerance:
                    allowed = exact_product(cfg.line_tolerance, Decimal(max(1, len(run))))
                    out.append(
                        FindingDraft(
                            "boq.subtotal.v1",
                            f"boq.subtotal:{did}:{ln.row_index}",
                            "arithmetic_mismatch",
                            "error",
                            render(
                                "boq.subtotal",
                                section=ln.section or "",
                                row=ln.row_index,
                                computed=fmt_ru(chk.computed),
                                stated=fmt_ru(ln.line_total),
                                difference=fmt_ru(chk.difference),
                                tolerance=fmt_ru(allowed),
                            ),
                            did,
                            expected=chk.computed,
                            actual=ln.line_total,
                            details={
                                "computed": dec_str(chk.computed),
                                "stated": dec_str(ln.line_total),
                                "difference": dec_str(chk.difference),
                            },
                            affected_fields=("line_total",),
                            affected_lines=(ln.row_index,),
                            evidence=tuple(_line_evidence(doc, ln, ["line_total"])),
                            line_ids=_line_ids(ln),
                        )
                    )
            run, incomplete = [], False
    return out


_PERCENT = re.compile(r"(\d{1,2}(?:[.,]\d+)?)\s*%")


def _vat_chain(doc: BoqDoc, cfg: ValidationConfig) -> list[FindingDraft]:
    def first(kind: str) -> LineIn | None:
        return next(
            (ln for ln in doc.lines if ln.row_kind == kind and ln.line_total is not None), None
        )

    net, vat, gross = first("total"), first("vat"), first("total_with_vat")
    out: list[FindingDraft] = []
    did = doc.document_id
    if net and vat and gross and None not in (net.line_total, vat.line_total, gross.line_total):
        assert net.line_total is not None and vat.line_total is not None
        assert gross.line_total is not None
        chk = check_sum([net.line_total, vat.line_total], gross.line_total, cfg.line_tolerance)
        if not chk.within_tolerance:
            out.append(
                FindingDraft(
                    "boq.vat_total.v1",
                    f"boq.vat_total:{did}",
                    "document_inconsistency",
                    "warning",
                    render(
                        "boq.vat_total",
                        net=fmt_ru(net.line_total),
                        vat=fmt_ru(vat.line_total),
                        computed=fmt_ru(chk.computed),
                        stated=fmt_ru(gross.line_total),
                        difference=fmt_ru(chk.difference),
                        tolerance=fmt_ru(exact_product(cfg.line_tolerance, Decimal(2))),
                    ),
                    did,
                    expected=chk.computed,
                    actual=gross.line_total,
                    details={
                        "computed": dec_str(chk.computed),
                        "stated": dec_str(gross.line_total),
                    },
                    affected_fields=("line_total",),
                    affected_lines=(net.row_index, vat.row_index, gross.row_index),
                    evidence=tuple(
                        e
                        for ln in (net, vat, gross)
                        for e in _line_evidence(doc, ln, ["line_total"])
                    ),
                    line_ids=_line_ids(net, vat, gross),
                )
            )
    if net and vat and net.line_total is not None and vat.line_total is not None:
        m = _PERCENT.search(vat.description or "")
        if m:
            rate = exact_product(Decimal(m.group(1).replace(",", ".")), Decimal("0.01"))
            expected = quant2(exact_product(net.line_total, rate))
            diff = exact_difference(expected, vat.line_total)
            if diff.copy_abs() > cfg.line_tolerance:
                out.append(
                    FindingDraft(
                        "boq.vat_rate.v1",
                        f"boq.vat_rate:{did}",
                        "document_inconsistency",
                        "warning",
                        render(
                            "boq.vat_rate",
                            rate=m.group(1),
                            net=fmt_ru(net.line_total),
                            computed=fmt_ru(expected),
                            stated=fmt_ru(vat.line_total),
                            difference=fmt_ru(diff),
                            tolerance=fmt_ru(cfg.line_tolerance),
                        ),
                        did,
                        expected=expected,
                        actual=vat.line_total,
                        details={"rate": str(rate), "difference": dec_str(diff)},
                        affected_fields=("line_total",),
                        affected_lines=(vat.row_index,),
                        evidence=tuple(_line_evidence(doc, vat, ["line_total"])),
                        line_ids=_line_ids(vat),
                    )
                )
    return out


def boq_findings(doc: BoqDoc, cfg: ValidationConfig) -> list[FindingDraft]:
    doc = doc.without_summary_rows()
    if not _items(doc):
        return [
            FindingDraft(
                "boq.no_lines.v1",
                f"boq.no_lines:{doc.document_id}",
                "missing",
                "warning",
                render("boq.no_lines"),
                doc.document_id,
            )
        ]
    return [
        *_boq_line_findings(doc, cfg),
        *_duplicate_codes(doc),
        *_sums(doc, cfg),
        *_vat_chain(doc, cfg),
    ]


# --------------------------------------------------------------------------- contract rules


LLM_UNLOCATED_RULE = "llm.unlocated.v1"
LLM_UNLOCATED_RU = "Значение получено моделью, источник в документе не найден — требуется проверка"


def contract_findings(doc: ContractDoc, cfg: ValidationConfig) -> list[FindingDraft]:
    out: list[FindingDraft] = []
    if doc.contract_number:
        # Contracts here are RU/KZ documents: the surrounding text is Cyrillic.
        candidate = homoglyph_candidate(doc.contract_number)
        if candidate:
            fid = doc.field_ids.get("contract_number")
            out.append(
                FindingDraft(
                    "contract.number_homoglyph.v1",
                    f"contract.number_homoglyph:{doc.document_id}",
                    "requires_review",
                    "warning",
                    render(
                        "contract.number_homoglyph", raw=doc.contract_number, candidate=candidate
                    ),
                    doc.document_id,
                    details={
                        "flag": "homoglyph_suspected",
                        "raw": doc.contract_number,
                        "candidate": candidate,
                    },
                    affected_fields=("contract_number",),
                    evidence=tuple(doc.evidence.get("contract_number", [])),
                    field_ids=(fid,) if fid else (),
                )
            )
    for name, value in doc.llm_unlocated:
        fid = doc.field_ids.get(name)
        out.append(
            FindingDraft(
                LLM_UNLOCATED_RULE,
                f"llm.unlocated:{doc.document_id}:{name}",
                "requires_review",
                "warning",
                LLM_UNLOCATED_RU,
                doc.document_id,
                details={"field": name, "value": value, "flag": "llm_unlocated"},
                affected_fields=(name,),
                field_ids=(fid,) if fid else (),
            )
        )
    out.extend(_field_flag_findings(doc))
    return out


OCR_LOW_QUALITY_FLAG = "ocr_low_quality"
AMOUNT_WORDS_RULE = "contract.amount_words_mismatch.v1"
OCR_LOW_QUALITY_RULE = "field.ocr_low_quality.v1"
FUZZY_MATCH_RULE = "field.fuzzy_match.v1"


def _words_value(flags: Sequence[str]) -> Decimal | None:
    for flag in flags:
        if flag.startswith(AMOUNT_WORDS_VALUE_PREFIX):
            try:
                return Decimal(flag[len(AMOUNT_WORDS_VALUE_PREFIX) :])
            except ArithmeticError:
                return None
    return None


def _field_flag_findings(doc: ContractDoc) -> list[FindingDraft]:
    """Deterministic findings from review flags the extraction stage attached to fields.

    Values are never changed. ``field_flags`` only holds fields no human has reviewed yet, so a
    review settles the question (the finding is not reproduced and is auto-resolved)."""
    out: list[FindingDraft] = []
    for name, flags in doc.field_flags:
        fid = doc.field_ids.get(name)
        ev = tuple(doc.evidence.get(name, []))
        common: dict[str, Any] = {
            "document_id": doc.document_id,
            "affected_fields": (name,),
            "evidence": ev,
            "field_ids": (fid,) if fid else (),
        }
        if name == "total_amount" and AMOUNT_WORDS_MISMATCH in flags:
            words = _words_value(flags)
            out.append(
                FindingDraft(
                    AMOUNT_WORDS_RULE,
                    f"contract.amount_words_mismatch:{doc.document_id}",
                    "requires_review",
                    "warning",
                    render(
                        "contract.amount_words_mismatch",
                        digits=fmt_ru(doc.total_amount) if doc.total_amount is not None else "—",
                        words=fmt_ru(words) if words is not None else "не определена",
                    ),
                    expected=words,
                    actual=doc.total_amount,
                    details={"field": name, "flag": AMOUNT_WORDS_MISMATCH},
                    **common,
                )
            )
        if OCR_LOW_QUALITY_FLAG in flags:
            page = ev[0]["page_no"] if ev else None
            out.append(
                FindingDraft(
                    OCR_LOW_QUALITY_RULE,
                    f"field.ocr_low_quality:{doc.document_id}:{name}",
                    "requires_review",
                    "info",
                    render(
                        "field.ocr_low_quality",
                        field=field_label_ru(name),
                        page=page if page else "—",
                    ),
                    details={"field": name, "flag": OCR_LOW_QUALITY_FLAG, "page_no": page},
                    **common,
                )
            )
        if FLAG_FUZZY in flags:
            out.append(
                FindingDraft(
                    FUZZY_MATCH_RULE,
                    f"field.fuzzy_match:{doc.document_id}:{name}",
                    "requires_review",
                    "info",
                    render("field.fuzzy_match", field=field_label_ru(name)),
                    details={"field": name, "flag": FLAG_FUZZY},
                    **common,
                )
            )
    return out


# --------------------------------------------------------------------------- compare


def _variant_label(v: vat_mod.Variant) -> str:
    basis = _BASIS_RU[v.basis]
    pct = (
        dec_str(exact_product(v.rate, Decimal(100)), min_places=0) + "%"
        if v.rate is not None
        else ""
    )
    if v.code == "plus_vat":
        return f"{basis} + НДС {pct}"
    if v.code == "minus_vat":
        return f"{basis} без НДС {pct}"
    return basis


def _boq_values(boq: BoqDoc) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    items = _summable_items(boq)
    computed = (
        exact_sum([ln.line_total for ln in items if ln.line_total is not None])
        if items and all(ln.line_total is not None for ln in items)
        else None
    )

    def stated(kind: str) -> Decimal | None:
        return next(
            (
                ln.line_total
                for ln in boq.lines
                if ln.row_kind == kind and ln.line_total is not None
            ),
            None,
        )

    return computed, stated("total"), stated("total_with_vat")


def compare_findings(
    contract: ContractDoc, boq: BoqDoc, cfg: ValidationConfig
) -> list[FindingDraft]:
    boq = boq.without_summary_rows()
    key = f"compare.contract_boq_total:{contract.document_id}:{boq.document_id}"
    rid = "compare.contract_boq_total.v1"
    docs = contract.document_id
    cfield = tuple(
        fid for n, fid in contract.field_ids.items() if n in ("total_amount", "contract_date")
    )

    def missing(what: str) -> list[FindingDraft]:
        return [
            FindingDraft(
                rid,
                key,
                "missing",
                "warning",
                render("compare.missing", what=what),
                docs,
                details={"missing": what},
                affected_fields=("total_amount",),
                evidence=tuple(contract.evidence.get("total_amount", [])),
                field_ids=cfield,
            )
        ]

    if contract.total_amount is None:
        return missing("не извлечена сумма договора")
    computed, stated_total, with_vat = _boq_values(boq)
    if computed is None and stated_total is None and with_vat is None:
        return missing("в ведомости нет распознанных итоговых значений")

    end = vat_mod.deadline_end(contract.contract_date, contract.deadline)
    decision = vat_mod.applicable_rates(contract.contract_date, end, cfg.vat_periods)
    variants = vat_mod.build_variants(computed, stated_total, with_vat, decision.rates)
    total = contract.total_amount
    matched = [
        v for v in variants if exact_difference(total, v.value).copy_abs() <= cfg.compare_tolerance
    ]
    closest = min(variants, key=lambda v: exact_difference(total, v.value).copy_abs())
    independent = [v for v in matched if not v.rate_dependent]

    def labels(vs: Sequence[vat_mod.Variant]) -> str:
        return "; ".join(dict.fromkeys(_variant_label(v) for v in vs))

    rates_txt = ", ".join(
        dec_str(exact_product(r, Decimal(100)), min_places=0) + "%" for r in decision.rates
    )
    details: dict[str, Any] = {
        "contract_total": dec_str(total),
        "contract_date": contract.contract_date.isoformat() if contract.contract_date else None,
        "boq": {
            "computed_sum": dec_str(computed) if computed is not None else None,
            "stated_total": dec_str(stated_total) if stated_total is not None else None,
            "total_with_vat": dec_str(with_vat) if with_vat is not None else None,
        },
        "vat_rates_tried": [str(r) for r in decision.rates],
        "vat_decision": decision.reason,
        "vat_rate_certain": decision.certain,
        "tolerance": dec_str(cfg.compare_tolerance),
        "currency": {
            "contract": contract.currency,
            "boq": None,
            "note": "BoQ currency is not extracted",
        },
        "variants": [
            {
                "label": _variant_label(v),
                "value": dec_str(v.value),
                "matched": v in matched,
            }
            for v in variants
        ],
    }
    evidence = (
        *contract.evidence.get("total_amount", []),
        *(
            e
            for ln in boq.lines
            if ln.row_kind in ("total", "total_with_vat")
            for e in _line_evidence(boq, ln, ["line_total"])
        ),
    )
    line_ids = _line_ids(*(ln for ln in boq.lines if ln.row_kind in ("total", "total_with_vat")))
    common: dict[str, Any] = {
        "document_id": docs,
        "expected": closest.value,
        "actual": total,
        "details": details,
        "affected_fields": ("total_amount",),
        "evidence": tuple(evidence),
        "line_ids": line_ids,
        "field_ids": cfield,
    }
    diff = exact_difference(total, closest.value)
    contract_s = fmt_ru(total)

    certain_match = independent or (matched if decision.certain else [])
    if certain_match:
        return [
            FindingDraft(
                rid,
                key,
                "document_inconsistency",
                "info",
                render("compare.consistent", contract=contract_s, variants=labels(certain_match)),
                **{**common, "expected": certain_match[0].value},
            )
        ]
    if matched:  # only rate-dependent matches and the rate is not certain
        details["consistent_under"] = labels(matched)
        return [
            FindingDraft(
                rid,
                key,
                "requires_review",
                "warning",
                render(
                    "compare.rate_uncertain",
                    reason=_RATE_REASON[decision.reason],
                    rates=rates_txt,
                    contract=contract_s,
                    matched=labels(matched),
                ),
                **{**common, "expected": matched[0].value},
            )
        ]
    template = "compare.review" if decision.certain else "compare.rate_uncertain_nomatch"
    return [
        FindingDraft(
            rid,
            key,
            "requires_review",
            "warning",
            render(
                template,
                reason=_RATE_REASON[decision.reason],
                rates=rates_txt,
                contract=contract_s,
                variants=labels(variants),
                closest=_variant_label(closest),
                closest_value=fmt_ru(closest.value),
                difference=fmt_ru(diff),
            ),
            **common,
        )
    ]


_RATE_REASON = {
    "date_missing": "дата договора не извлечена",
    "spans_boundary": "срок договора пересекает дату смены ставки",
    "single": "ставка определена по дате договора",
    "deadline_unknown": "ставка определена по дате договора, срок договора не установлен",
}


# --------------------------------------------------------------------------- evaluate


def inputs_digest(boqs: Sequence[BoqDoc], contracts: Sequence[ContractDoc]) -> str:
    payload = {
        "boq": [
            {
                "doc": str(b.document_id),
                "lines": [
                    [
                        ln.row_index, ln.row_kind, ln.item_code, ln.description, ln.unit_raw,
                        ln.quantity_raw, ln.unit_price_raw, ln.line_total_raw, list(ln.flags),
                    ]
                    for ln in b.lines
                ],
            }
            for b in boqs
        ],
        "contracts": [
            {
                "doc": str(c.document_id),
                "number": c.contract_number,
                "date": c.contract_date,
                "total": c.total_amount,
                "currency": c.currency,
                "deadline": c.deadline,
                "llm_unlocated": c.llm_unlocated,
                "supplementary": c.supplementary,
                **({"field_flags": c.field_flags} if c.field_flags else {}),
            }
            for c in contracts
        ],
    }  # fmt: skip
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode()
    ).hexdigest()


def _group(result: EvalResult, name: str, key: str, fn: Callable[[], list[FindingDraft]]) -> None:
    try:
        result.drafts.extend(fn())
    except Exception as exc:  # isolation: reported as rule_error, never a silent pass
        result.failed_groups.append(name)
        result.drafts.append(
            FindingDraft(
                "rule_error.v1",
                f"rule_error:{key}",
                "rule_error",
                "error",
                render("rule_error", group=name, error=type(exc).__name__),
                details={"group": name, "error": type(exc).__name__, "message": str(exc)[:500]},
            )
        )


def evaluate(
    boqs: Sequence[BoqDoc], contracts: Sequence[ContractDoc], cfg: ValidationConfig | None = None
) -> EvalResult:
    """Run all rules. ``boqs``/``contracts`` are ordered oldest -> newest; the comparison uses
    the newest of each kind and notes when several exist (the reviewer confirms the choice)."""
    cfg = cfg or ValidationConfig()
    result = EvalResult(inputs_hash=inputs_digest(boqs, contracts))
    for b in boqs:
        _group(result, "boq", f"boq:{b.document_id}", partial(boq_findings, b, cfg))
    for c in contracts:
        _group(result, "contract", f"contract:{c.document_id}", partial(contract_findings, c, cfg))
    primary = [c for c in contracts if not c.supplementary]
    if primary and boqs:
        contract, boq = primary[-1], boqs[-1]

        def compare() -> list[FindingDraft]:
            out = compare_findings(contract, boq, cfg)
            for kind, docs in (("договор", primary), ("ведомость объёмов", boqs)):
                if len(docs) > 1:
                    out.append(
                        FindingDraft(
                            "compare.selection.v1",
                            f"compare.selection:{kind}",
                            "requires_review",
                            "info",
                            render("compare.selection", kind=kind, count=len(docs)),
                            details={"kind": kind, "count": len(docs)},
                        )
                    )
            return out

        _group(result, "compare", "compare", compare)
    return result
