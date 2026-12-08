"""Thesis Results tables (Assignment 9, Tables 1-5) rendered from a stored analysis export.

Pure read-only formatter: every number comes from CSV/JSON files written by research analysis
(``condition_accuracy.csv``, ``contrasts.csv``, ``error_categories(_labelled).csv``,
``response_consistency.csv``, ``manifest.json``, ``calls.csv``). A missing input renders as
"—" and is listed at the end; nothing is estimated or entered by hand.

Derived values (documented, arithmetic only):
- Table 2 standard/variant accuracy = mean of the three per-language stored accuracies of the
  field (the plan averages over languages); difference/CI come from contrast C1 (stored).
- Table 3 cells sum stored counts / denominators over conditions of one terminology.

CLI: ``python -m qurylys.research.thesis_report EXPORT_DIR --out OUT_DIR``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

DASH = "—"
NOTICE = "Generated from stored analysis outputs; no values are entered by hand"
MACRO = "__macro__"
ALL_FIELDS = "__all__"

DOC_TYPES: tuple[tuple[str, str], ...] = (("contract", "Contracts"), ("boq", "Bills of quantities"))
LANGS: tuple[tuple[str, str, str], ...] = (
    ("RU", "Russian", "S1"),
    ("KZ", "Kazakh", "S2"),
    ("MIX", "Mixed", "S3"),
)
CONTRACT_FIELDS: tuple[tuple[str, str], ...] = (
    ("contract_number", "Contract number"),
    ("contract_date", "Contract date"),
    ("customer", "Customer"),
    ("contractor", "Contractor"),
    ("total_amount", "Total amount"),
    ("completion_deadline", "Completion deadline"),
)
BOQ_FIELDS: tuple[tuple[str, str], ...] = (
    ("item_code", "Item code"),
    ("description", "Description"),
    ("unit", "Unit"),
    ("quantity", "Quantity"),
    ("unit_price", "Unit price"),
    ("line_total", "Line total"),
)
ERROR_ROWS: tuple[tuple[str, str], ...] = (
    ("missing", "Missing"),
    ("incorrect", "Wrong value"),
    ("wrong_field", "Wrong field"),
    ("hallucinated", "Unsupported value"),
    ("invalid_json", "Invalid JSON"),
    ("infra_failure", "Service failure (separate label)"),
)
# analysis_variant -> Table 4 row label
SENS_ROWS: tuple[tuple[str, str], ...] = (
    ("ALL", "Main analysis"),
    ("EXCL_INFRA", "Without service failures"),
    ("ALL_BOQ5", "Without description field"),
)
_LANG_CODE = {"RU": "RU", "KZ": "KZ", "KK": "KZ", "MIX": "MIX", "MIXED": "MIX"}


@dataclass
class Table:
    title: str
    header: list[str]
    rows: list[list[str]]
    notes: list[str] = field(default_factory=list)


@dataclass
class Report:
    header_lines: list[str]
    tables: list[Table]
    missing: list[str]


# --- number formatting -----------------------------------------------------------------------


def _round1(x: float) -> str:
    d = Decimal(repr(x)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    if d == 0:
        d = abs(d)
    return f"{d:.1f}"


def pct(share: float | None) -> str:
    """Share in 0..1 -> percent with one decimal."""
    return DASH if share is None else _round1(share * 100.0)


def pp(v: float | None) -> str:
    return DASH if v is None else _round1(v)


def ci(lo: float | None, hi: float | None) -> str:
    return DASH if lo is None or hi is None else f"[{_round1(lo)}; {_round1(hi)}]"


# --- input access ----------------------------------------------------------------------------


def _num(v: str | None) -> float | None:
    if v is None or v.strip() == "":
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _cond(name: str) -> tuple[str, str] | None:
    """RU_S / RU_STANDARD / MIXED_VARIANT -> (lang code, 'S'|'V')."""
    lang, _, term = name.upper().partition("_")
    if lang not in _LANG_CODE or term[:1] not in ("S", "V"):
        return None
    return _LANG_CODE[lang], term[:1]


class _Export:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.missing: list[str] = []
        self._cache: dict[str, list[dict[str, str]] | None] = {}

    def rows(self, *names: str) -> list[dict[str, str]]:
        """First existing file among ``names`` (preference order); [] and a note otherwise."""
        for name in names:
            if name not in self._cache:
                p = self.root / name
                if p.is_file():
                    with p.open(encoding="utf-8", newline="") as fh:
                        self._cache[name] = list(csv.DictReader(fh))
                else:
                    self._cache[name] = None
            got = self._cache[name]
            if got is not None:
                return got
        self.note(f"file {' or '.join(names)}")
        return []

    def note(self, what: str) -> None:
        if what not in self.missing:
            self.missing.append(what)


# --- tables ----------------------------------------------------------------------------------


def _accuracy_index(
    ex: _Export,
) -> dict[tuple[str, str, str, str, str], tuple[float | None, int]]:
    out: dict[tuple[str, str, str, str, str], tuple[float | None, int]] = {}
    for r in ex.rows("condition_accuracy.csv"):
        c = _cond(r["condition"])
        if c is None:
            continue
        out[(r["analysis_variant"], r["doc_type"], c[0], c[1], r["field_name"])] = (
            _num(r.get("accuracy")),
            int(float(r.get("n_docs") or 0)),
        )
    return out


def _contrast_index(ex: _Export) -> dict[tuple[str, str, str, str], tuple[float | None, ...]]:
    out: dict[tuple[str, str, str, str], tuple[float | None, ...]] = {}
    for r in ex.rows("contrasts.csv", "contrasts_thesis_v1.csv"):
        out[(r["analysis_variant"], r["doc_type"], r["contrast_id"], r["field_name"])] = (
            _num(r.get("estimate_pp")),
            _num(r.get("ci_low_pp")),
            _num(r.get("ci_high_pp")),
        )
    return out


def table1(ex: _Export) -> Table:
    acc, con = _accuracy_index(ex), _contrast_index(ex)
    rows: list[list[str]] = []
    for dt, dt_label in DOC_TYPES:
        for lc, lang_label, cid in LANGS:
            s = acc.get(("ALL", dt, lc, "S", MACRO))
            v = acc.get(("ALL", dt, lc, "V", MACRO))
            d = con.get(("ALL", dt, cid, MACRO))
            n = s[1] if s else (v[1] if v else None)
            cells = [
                dt_label,
                lang_label,
                str(n) if n else DASH,
                pct(s[0]) if s else DASH,
                pct(v[0]) if v else DASH,
                pp(d[0]) if d else DASH,
                ci(d[1], d[2]) if d else DASH,
            ]
            if DASH in cells[2:]:
                ex.note(f"Table 1: {dt_label} / {lang_label}")
            rows.append(cells)
    return Table(
        "Table 1. Accuracy by terminology, document type and language",
        [
            "Document type",
            "Language",
            "Excerpts (n)",
            "Standard accuracy, %",
            "Variant accuracy, %",
            "Difference, pp (variant − standard)",  # noqa: RUF001
            "95% CI, pp",
        ],
        rows,
    )


def table2(ex: _Export) -> Table:
    acc, con = _accuracy_index(ex), _contrast_index(ex)
    rows: list[list[str]] = []
    for dt, dt_label in DOC_TYPES:
        for fname, flabel in CONTRACT_FIELDS if dt == "contract" else BOQ_FIELDS:
            means: list[str] = []
            for t in ("S", "V"):
                vals = [acc.get(("ALL", dt, lc, t, fname)) for lc, _, _ in LANGS]
                if all(x is not None and x[0] is not None for x in vals):
                    nums = [x[0] for x in vals if x is not None and x[0] is not None]
                    means.append(pct(sum(nums) / len(nums)))
                else:
                    means.append(DASH)
            d = con.get(("ALL", dt, "C1", fname))
            cells = [
                dt_label,
                flabel,
                means[0],
                means[1],
                pp(d[0]) if d else DASH,
                ci(d[1], d[2]) if d else DASH,
            ]
            if DASH in cells[2:]:
                ex.note(f"Table 2: {dt_label} / {flabel}")
            rows.append(cells)
    return Table(
        "Table 2. Accuracy by field (averaged over the three languages)",
        [
            "Document type",
            "Field",
            "Standard accuracy, %",
            "Variant accuracy, %",
            "Difference, pp",
            "95% CI, pp",
        ],
        rows,
        [
            "Standard/variant: mean of the three stored per-language accuracies; "
            "difference and CI: stored contrast C1."
        ],
    )


def _error_code(r: Mapping[str, str]) -> str:
    return r.get("error_category", "")


def table3(ex: _Export) -> Table:
    rows_in = [
        r
        for r in ex.rows("error_categories_labelled.csv", "error_categories.csv")
        if r.get("field_name") == ALL_FIELDS
    ]
    counts: dict[tuple[str, str, str], int] = {}
    denom: dict[tuple[str, str], int] = {}
    seen_den: dict[tuple[str, str, str], int] = {}
    for r in rows_in:
        c = _cond(r["condition"])
        if c is None:
            continue
        dt, t = r["doc_type"], c[1]
        counts[(dt, t, _error_code(r))] = counts.get((dt, t, _error_code(r)), 0) + int(
            float(r["count"])
        )
        key = (dt, r["condition"], "")
        r_den = int(float(r["denominator"]))
        if key not in seen_den:  # one denominator per (doc type, condition)
            seen_den[key] = r_den
            denom[(dt, t)] = denom.get((dt, t), 0) + r_den
    rows: list[list[str]] = []
    for code, label in ERROR_ROWS:
        cells = [label]
        for dt, _ in DOC_TYPES:
            for t in ("S", "V"):
                den = denom.get((dt, t))
                n = counts.get((dt, t, code))
                if den and n is not None:
                    cells.append(f"{n} ({_round1(n / den * 100.0)}%)")
                else:
                    cells.append(DASH)
                    ex.note(f"Table 3: {label} / {dt} / {'standard' if t == 'S' else 'variant'}")
        rows.append(cells)
    notes = [
        f"Denominator ({label}, {'standard' if t == 'S' else 'variant'}): "
        + (f"{denom[(dt, t)]} field predictions" if (dt, t) in denom else DASH)
        for dt, label in DOC_TYPES
        for t in ("S", "V")
    ]
    return Table(
        "Table 3. Error codes by terminology and document type, n (%)",
        [
            "Error code",
            "Contracts, standard",
            "Contracts, variant",
            "Bills of quantities, standard",
            "Bills of quantities, variant",
        ],
        rows,
        notes,
    )


def table4(ex: _Export) -> Table:
    con = _contrast_index(ex)
    rows: list[list[str]] = []
    for _, lang_label, cid in LANGS:
        for variant, label in SENS_ROWS:
            cells = [lang_label, label]
            for dt, dt_label in DOC_TYPES:
                if dt == "contract" and variant == "ALL_BOQ5":
                    cells += ["not applicable", "not applicable"]
                    continue
                d = con.get((variant, dt, cid, MACRO))
                if d is None or d[0] is None:
                    cells += [DASH, DASH]
                    ex.note(f"Table 4: {lang_label} / {label} / {dt_label}")
                else:
                    cells += [pp(d[0]), ci(d[1], d[2])]
            rows.append(cells)
    return Table(
        "Table 4. Terminology effect in the sensitivity analyses (variant − standard, pp)",  # noqa: RUF001
        [
            "Language",
            "Analysis",
            "Contracts: difference, pp",
            "Contracts: 95% CI",
            "Bills of quantities: difference, pp",
            "Bills of quantities: 95% CI",
        ],
        rows,
    )


def table5(ex: _Export) -> Table:
    idx: dict[tuple[str, str], tuple[float | None, int, str]] = {}
    for r in ex.rows("response_consistency.csv"):
        if r.get("language", "").upper() != "POOLED":
            continue
        t = r.get("terminology", "").upper()[:1]
        empty = r.get("n_consistent_all_none")
        idx[(r["doc_type"], t)] = (
            _num(r.get("share")),
            int(float(r.get("n_positions") or 0)),
            DASH if empty in (None, "") else str(int(float(empty))),
        )
    rows: list[list[str]] = []
    for t, label in (("S", "Standard"), ("V", "Variant")):
        cells = [label]
        for dt, dt_label in DOC_TYPES:
            got = idx.get((dt, t))
            if got is None or got[0] is None:
                cells.append(DASH)
                ex.note(f"Table 5: {label} / {dt_label}")
            else:
                cells.append(pct(got[0]))
        rows.append(cells)
    notes = [
        f"Positions ({label}, {'standard' if t == 'S' else 'variant'}): "
        + (
            f"{idx[(dt, t)][1]}; consistent because all three runs were empty: {idx[(dt, t)][2]}"
            if (dt, t) in idx
            else DASH
        )
        for dt, label in DOC_TYPES
        for t in ("S", "V")
    ]
    return Table(
        "Table 5. Response consistency across runs, % of complete field positions",
        [
            "Terminology",
            "Contracts: consistent fields, %",
            "Bills of quantities: consistent fields, %",
        ],
        rows,
        notes,
    )


# --- header ----------------------------------------------------------------------------------


def _find(obj: object, key: str) -> str | None:
    if isinstance(obj, dict):
        if isinstance(obj.get(key), str):
            return str(obj[key])
        for v in obj.values():
            got = _find(v, key)
            if got:
                return got
    return None


def build_report(export_dir: Path) -> Report:
    ex = _Export(export_dir)
    manifest_path = export_dir / "manifest.json"
    sha = DASH
    profile = DASH
    if manifest_path.is_file():
        sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        try:
            m = json.loads(manifest_path.read_text(encoding="utf-8"))
        except ValueError:
            m = {}
        proto = (m.get("freeze_manifest") or {}).get("protocol") or {}
        profile = str(proto.get("id")) if proto.get("id") else DASH
    else:
        ex.note("manifest.json (sha256, profile id)")
    run_ids: list[str] = []
    calls = export_dir / "calls.csv"
    if calls.is_file():
        with calls.open(encoding="utf-8", newline="") as fh:
            run_ids = sorted({r["run_id"] for r in csv.DictReader(fh) if r.get("run_id")})
    run = ", ".join(run_ids) if run_ids else DASH
    if profile == DASH and manifest_path.is_file():
        ex.note("profile id (manifest.json freeze_manifest.protocol.id)")
    if run == DASH:
        ex.note("run id (calls.csv run_id)")
    header = [
        f"Source export: {export_dir}",
        f"Manifest sha256: {sha}",
        f"Run id: {run}",
        f"Profile id: {profile}",
        NOTICE,
    ]
    tables = [table1(ex), table2(ex), table3(ex), table4(ex), table5(ex)]
    return Report(header, tables, ex.missing)


# --- rendering -------------------------------------------------------------------------------


def _md_cell(s: str) -> str:
    return s.replace("|", "\\|")


def render_markdown(rep: Report) -> str:
    out = ["\n".join(f"{line}  " for line in rep.header_lines), ""]
    for t in rep.tables:
        out.append(f"### {t.title}")
        out.append("")
        out.append("| " + " | ".join(_md_cell(h) for h in t.header) + " |")
        out.append("|" + "|".join("---" for _ in t.header) + "|")
        out += ["| " + " | ".join(_md_cell(c) for c in r) + " |" for r in t.rows]
        out.append("")
        out += [f"*{n}*  " for n in t.notes]
        if t.notes:
            out.append("")
    out.append("### Missing inputs")
    out.append("")
    out += [f"- {m}" for m in rep.missing] if rep.missing else ["None."]
    return "\n".join(out) + "\n"


def render_html(rep: Report) -> str:
    e = html.escape
    parts = [
        "<!DOCTYPE html>",
        '<html><head><meta charset="utf-8"><title>Thesis tables</title>',
        "</head><body>",
    ]
    parts += [f"<p>{e(line)}</p>" for line in rep.header_lines]
    for t in rep.tables:
        parts.append(f'<h3>{e(t.title)}</h3>\n<table border="1">')
        parts.append("<tr>" + "".join(f"<th>{e(h)}</th>" for h in t.header) + "</tr>")
        parts += ["<tr>" + "".join(f"<td>{e(c)}</td>" for c in r) + "</tr>" for r in t.rows]
        parts.append("</table>")
        parts += [f"<p><em>{e(n)}</em></p>" for n in t.notes]
    parts.append("<h3>Missing inputs</h3>")
    if rep.missing:
        parts.append("<ul>" + "".join(f"<li>{e(m)}</li>" for m in rep.missing) + "</ul>")
    else:
        parts.append("<p>None.</p>")
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m qurylys.research.thesis_report")
    ap.add_argument("export_dir", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    if not a.export_dir.is_dir():
        print(f"export dir not found: {a.export_dir}", file=sys.stderr)
        return 2
    rep = build_report(a.export_dir)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "thesis_tables.md").write_text(render_markdown(rep), encoding="utf-8")
    (a.out / "thesis_tables.html").write_text(render_html(rep), encoding="utf-8")
    print(
        f"wrote {a.out / 'thesis_tables.md'} and {a.out / 'thesis_tables.html'}; "
        f"missing inputs: {len(rep.missing)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
