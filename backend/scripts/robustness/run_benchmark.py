# ruff: noqa: RUF001
"""Scan-robustness benchmark runner: real product pipeline, rule-only, in-process.

Run from backend/ after ``make_degraded.py`` (needs tesseract + var/tessdata rus/kaz/eng):

    uv run python scripts/robustness/run_benchmark.py                  # run missing + report
    uv run python scripts/robustness/run_benchmark.py --workers 3     # parallel, OMP_THREAD_LIMIT=1
    uv run python scripts/robustness/run_benchmark.py --only blur,stamp --sources contract_kk
    uv run python scripts/robustness/run_benchmark.py --report-only    # re-aggregate cached results

Per-file results are cached in var/robustness/results/<id>.json (delete to re-run). The report
writes var/robustness/results.json and docs/ROBUSTNESS_BENCHMARK.md. The hand-written section
between the FINDINGS markers of the doc is preserved on regeneration.

Scoring (no model, no LLM):
* contract fields: gold and prediction go through ``evaluation.normalize.normalize`` and must be
  EXACTLY equal (completion_deadline: parsed dict equality, as in the e2e tests). Outcomes:
  correct / not_found (pipeline produced nothing) / wrong (a value that differs from gold).
* BoQ item lines: ``evaluation.boq_matching.match_lines`` on item codes; per column
  (item_code, description, unit, quantity, unit_price, line_total) correct / missing / wrong.
  Line recall = share of gold lines whose item_code was matched by code AND read correctly.
"""

from __future__ import annotations

import argparse
import difflib
import importlib
import json
import os
import re
import statistics
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
SYN = ROOT / "datasets" / "synthetic"
OUT = ROOT / "var" / "robustness"
DOC = ROOT / "docs" / "ROBUSTNESS_BENCHMARK.md"
SRC = ROOT / "backend" / "src" / "qurylys"

CONTRACT_FIELDS = (
    "contract_number", "contract_date", "customer", "contractor",
    "total_amount", "currency", "completion_deadline",
)  # fmt: skip
BOQ_COLUMNS = ("item_code", "description", "unit", "quantity", "unit_price", "line_total")
KK_LETTERS = "әғқңөұүһі"
KK_FOLD = str.maketrans("әғқңөұүһі", "агкноуухи")
FINDINGS_BEGIN = "<!-- FINDINGS:BEGIN -->"
FINDINGS_END = "<!-- FINDINGS:END -->"

# --------------------------------------------------------------------------- scoring


def _loads(v: str | None) -> Any:
    if v is None:
        return None
    s = v.strip()
    if s.startswith("{"):
        try:
            return json.loads(s)
        except ValueError:
            return v
    return v


def score_contract(output: Any, gold: dict[str, Any]) -> dict[str, dict[str, Any]]:
    from qurylys.evaluation.normalize import normalize

    by = {f.field_name: f for f in output.fields} if output is not None else {}
    res: dict[str, dict[str, Any]] = {}
    for name in CONTRACT_FIELDS:
        want = gold["expected"][name]
        f = by.get(name)
        raw = _loads(f.normalized_value) if f is not None and f.found else None
        if raw is None:
            res[name] = {"status": "not_found", "gold": want, "pred": None}
            continue
        if name == "completion_deadline":
            ok = isinstance(raw, dict) and raw == want
            g, p = want, raw
        else:
            g, p = normalize(name, want), normalize(name, raw)
            ok = p is not None and p == g
        if p is None:
            res[name] = {"status": "not_found", "gold": g, "pred": None}
        else:
            res[name] = {"status": "correct" if ok else "wrong", "gold": g, "pred": p,
                         "pred_raw": f.raw_value if f is not None else None,
                         "rule_id": f.rule_id if f is not None else None}  # fmt: skip
    return res


def _dec(v: Decimal | None) -> str | None:
    from qurylys.evaluation.normalize import normalize

    return None if v is None else normalize("quantity", v)


def score_boq(output: Any, gold: dict[str, Any]) -> dict[str, Any]:
    from qurylys.evaluation.boq_matching import match_lines
    from qurylys.evaluation.normalize import normalize

    gold_items = [i for i in gold["expected_items"] if i.get("row_kind") == "item"]
    pred = [ln for ln in (output.boq_lines if output is not None else ()) if ln.row_kind == "item"]
    gcodes = [normalize("item_code", g["item_code"]) for g in gold_items]
    m = match_lines(gcodes, [p.item_code for p in pred])
    lines: list[dict[str, Any]] = []
    for gm in m.matches:
        g = gold_items[gm.gold_index]
        cols: dict[str, dict[str, Any]] = {}
        p = pred[gm.pred_index] if gm.pred_index is not None else None
        pv: dict[str, str | None] = {}
        if p is not None:
            pv = {
                "item_code": normalize("item_code", p.item_code),
                "description": normalize("description", p.description),
                "unit": normalize("unit", p.unit_normalized or p.unit_raw),
                "quantity": _dec(p.quantity),
                "unit_price": _dec(p.unit_price),
                "line_total": _dec(p.line_total),
            }
        gv = {
            "item_code": gcodes[gm.gold_index],
            "description": normalize("description", g["description"]),
            "unit": normalize("unit", g["unit_normalized"]),
            "quantity": normalize("quantity", g["quantity"]),
            "unit_price": normalize("unit_price", g["unit_price"]),
            "line_total": normalize("line_total", g["line_total"]),
        }
        for c in BOQ_COLUMNS:
            got = pv.get(c)
            st = "missing"
            if p is not None and got is not None:
                st = "correct" if got == gv[c] else "wrong"
            cols[c] = {"status": st, "gold": gv[c], "pred": got}
        lines.append({"gold_index": gm.gold_index, "method": gm.method, "cols": cols})
    return {"n_gold": len(gold_items), "n_pred_items": len(pred), "n_spurious": m.n_spurious,
            "lines": lines}  # fmt: skip


# --------------------------------------------------------------------------- one file


def process_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Run the product pipeline on one degraded PDF (module-level: picklable for the pool)."""
    from qurylys.document_processing import pipeline as pipeline_mod
    from qurylys.jobs import pymupdf_runner
    from qurylys.jobs.runner import PermanentPipelineError

    ocr_tables = bool(entry.get("_ocr_tables"))
    if ocr_tables:  # experimental scanned-table reading; OFF by default in the product
        os.environ["QURYLYS_OCR_TABLE_MAX_PAGES"] = "10"
    else:
        os.environ.pop("QURYLYS_OCR_TABLE_MAX_PAGES", None)
    captured: dict[str, Any] = {}
    orig = pipeline_mod.run

    def wrapped(*a: Any, **k: Any) -> Any:
        r = orig(*a, **k)
        captured["r"] = r
        return r

    pipeline_mod.run = wrapped
    gold = json.loads((SYN / f"{entry['source']}.json").read_text(encoding="utf-8"))
    pdf = ROOT / entry["pdf"]
    rec: dict[str, Any] = {k: entry[k] for k in
                           ("id", "source", "language", "doc_type", "degradation", "level",
                            "level_label", "seed", "params")}  # fmt: skip
    rec["mode"] = "ocr_tables" if ocr_tables else "default"
    t0 = time.perf_counter()
    output = None
    try:
        output = pymupdf_runner.PymupdfPipelineRunner().run(pdf, methods=("rule",))
        rec["status"] = "ok"
    except PermanentPipelineError as exc:
        rec["status"] = f"failed:{exc.category}"
        rec["error"] = str(exc)
    except Exception as exc:  # recorded, never hidden
        rec["status"] = f"crash:{type(exc).__name__}"
        rec["error"] = str(exc)
    rec["time_s"] = round(time.perf_counter() - t0, 2)
    r = captured.get("r")
    conf = list(r.ocr_mean_confidence.values()) if r is not None else []
    rec["ocr_pages"] = list(r.ocr_pages) if r is not None else []
    rec["pages"] = len(r.inspection.pages) if r is not None and r.inspection else None
    rec["ocr_mean_confidence"] = round(sum(conf) / len(conf), 2) if conf else None
    rec["stage_errors"] = dict(output.stage_errors) if output is not None else {}
    rec["stage_timings_ms"] = dict(output.stage_timings) if output is not None else {}
    rec["detected_language"] = output.language if output is not None else None
    ocr_text: list[str] = []
    if r is not None:
        for pb in r.pages:
            if pb.page_no in r.ocr_pages:
                ocr_text.append("\n".join(ln.text for b in pb.blocks for ln in b.lines))
    rec["ocr_text"] = ocr_text
    if entry["doc_type"] == "contract":
        rec["fields"] = score_contract(output, gold)
    else:
        rec["boq"] = score_boq(output, gold)
    return rec


def result_name(entry: dict[str, Any]) -> str:
    return str(entry["id"]) + ("__ot" if entry.get("_ocr_tables") else "")


def run_all(entries: list[dict[str, Any]], out_dir: Path, workers: int) -> None:
    rdir = out_dir / "results"
    rdir.mkdir(parents=True, exist_ok=True)
    todo = [e for e in entries if not (rdir / f"{result_name(e)}.json").exists()]
    print(f"{len(entries) - len(todo)} cached, {len(todo)} to run (workers={workers})", flush=True)
    if not todo:
        return

    def save(rec: dict[str, Any]) -> None:
        name = rec["id"] + ("__ot" if rec.get("mode") == "ocr_tables" else "")
        (rdir / f"{name}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1))
        print(f"  {name}: {rec['status']} {rec['time_s']}s conf={rec['ocr_mean_confidence']}",
              flush=True)  # fmt: skip

    if workers <= 1:
        for e in todo:
            save(process_entry(e))
        return
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    import multiprocessing as mp

    with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn")) as ex:
        for rec in ex.map(process_entry, todo):
            save(rec)


# --------------------------------------------------------------------------- aggregation


def pct(a: int | float, b: int | float) -> str:
    return "-" if not b else f"{100 * a / b:.0f}"


def contract_counts(recs: list[dict[str, Any]]) -> tuple[int, int, int, int]:
    c = Counter(f["status"] for r in recs if "fields" in r for f in r["fields"].values())
    n = sum(c.values())
    return n, c["correct"], c["not_found"], c["wrong"]


def boq_counts(recs: list[dict[str, Any]]) -> dict[str, Any]:
    n_gold = recall = 0
    cols: dict[str, Counter[str]] = {c: Counter() for c in BOQ_COLUMNS}
    spurious = 0
    for r in recs:
        if "boq" not in r:
            continue
        spurious += r["boq"]["n_spurious"]
        for ln in r["boq"]["lines"]:
            n_gold += 1
            if ln["method"] == "item_code" and ln["cols"]["item_code"]["status"] == "correct":
                recall += 1
            for c in BOQ_COLUMNS:
                cols[c][ln["cols"][c]["status"]] += 1
    tot = sum(sum(c.values()) for c in cols.values())
    ok = sum(c["correct"] for c in cols.values())
    wr = sum(c["wrong"] for c in cols.values())
    return {"n_gold": n_gold, "recall": recall, "cells": tot, "cells_correct": ok,
            "cells_wrong": wr, "per_col": {c: dict(v) for c, v in cols.items()},
            "spurious": spurious}  # fmt: skip


def group(recs: list[dict[str, Any]], key: Any) -> dict[Any, list[dict[str, Any]]]:
    g: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    for r in recs:
        g[key(r)].append(r)
    return g


def order_key(rec_key: tuple[str, int]) -> tuple[int, int]:
    from make_degraded import DEGRADATIONS

    names = ["clean", *DEGRADATIONS]
    return names.index(rec_key[0]), rec_key[1]


def headline_rows(
    recs: list[dict[str, Any]], recs_ot: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    rows = []
    ot_by = group(recs_ot, lambda r: (r["degradation"], r["level"]))
    for (deg, lv), rs in sorted(group(recs, lambda r: (r["degradation"], r["level"])).items(),
                                key=lambda kv: order_key(kv[0])):  # fmt: skip
        n, ok, nf, wr = contract_counts(rs)
        b = boq_counts(rs)
        confs = [r["ocr_mean_confidence"] for r in rs if r["ocr_mean_confidence"] is not None]
        rows.append({
            "degradation": deg, "level": lv, "label": rs[0]["level_label"], "files": len(rs),
            "contract": {"n": n, "correct": ok, "not_found": nf, "wrong": wr},
            "boq": b,
            "boq_ocr_tables": boq_counts(ot_by.get((deg, lv), [])),
            "ocr_conf_mean": round(statistics.mean(confs), 1) if confs else None,
            "time_s_mean": round(statistics.mean(r["time_s"] for r in rs), 1),
            "text_yield_pct": round(
                100 * statistics.mean(
                    sum(len(t) for t in r["ocr_text"]) / max(1, len(gt_text(r["source"])))
                    for r in rs
                ), 0,
            ),
            "not_ocrd_files": sum(1 for r in rs if not r["ocr_pages"]),
            "failed_files": sum(1 for r in rs if r["status"] != "ok"),
            "stage_error_files": sum(1 for r in rs if r["stage_errors"]),
        })  # fmt: skip
    return rows


def md_headline(rows: list[dict[str, Any]]) -> str:
    out = ["| degradation | level | files | contract acc % | not_found % | WRONG % "
           "| BoQ recall % (default) | BoQ recall % (OCR tables) | BoQ cell acc % (OCR tables) "
           "| BoQ cell WRONG % (OCR tables) | OCR conf | OCR chars % of GT | s/file "
           "| stage-err files |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for r in rows:
        c, b0, b = r["contract"], r["boq"], r["boq_ocr_tables"]
        out.append(
            f"| {r['degradation']} | {r['level']} ({r['label']}) | {r['files']} "
            f"| {pct(c['correct'], c['n'])} | {pct(c['not_found'], c['n'])} "
            f"| {pct(c['wrong'], c['n'])} | {pct(b0['recall'], b0['n_gold'])} "
            f"| {pct(b['recall'], b['n_gold'])} "
            f"| {pct(b['cells_correct'], b['cells'])} | {pct(b['cells_wrong'], b['cells'])} "
            f"| {r['ocr_conf_mean'] if r['ocr_conf_mean'] is not None else '-'} "
            f"| {r['text_yield_pct']:.0f} | {r['time_s_mean']} | {r['stage_error_files']} |"
        )
    return "\n".join(out)


def md_by_language(recs: list[dict[str, Any]], recs_ot: list[dict[str, Any]]) -> str:
    langs = ("ru", "kk", "mixed")
    out = ["Cell format: contract `correct/not_found/WRONG` fields in % (n fields in brackets; "
           "7 per contract file), BoQ (experimental OCR-tables mode; the default mode reads no "
           "scanned tables) `line recall / cell acc` in %. `-` = no such fixture.",
           "",
           "| degradation | level | "
           + " | ".join(f"{lg} contract | {lg} BoQ" for lg in langs) + " |",
           "|---|---|" + "---|---|" * len(langs)]  # fmt: skip
    g = group(recs, lambda r: (r["degradation"], r["level"]))
    go = group(recs_ot, lambda r: (r["degradation"], r["level"]))
    for key in sorted(g, key=order_key):
        cells = []
        for lg in langs:
            rs = [r for r in g[key] if r["language"] == lg]
            n, ok, nf, wr = contract_counts(rs)
            b = boq_counts([r for r in go.get(key, []) if r["language"] == lg])
            cells.append("-" if not n else f"{pct(ok, n)}/{pct(nf, n)}/{pct(wr, n)} [{n}]")
            cells.append(
                "-"
                if not b["n_gold"]
                else f"{pct(b['recall'], b['n_gold'])} / {pct(b['cells_correct'], b['cells'])}"
            )
        out.append(f"| {key[0]} | {key[1]} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def wrong_values(recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in recs:
        for name, f in r.get("fields", {}).items():
            if f["status"] == "wrong":
                out.append({"scope": "contract", "id": r["id"], "degradation": r["degradation"],
                            "level": r["level"], "field": name, "gold": f["gold"],
                            "pred": f["pred"], "rule_id": f.get("rule_id")})  # fmt: skip
        for ln in r.get("boq", {}).get("lines", []):
            for c, v in ln["cols"].items():
                if v["status"] == "wrong" and c != "description":
                    out.append({"scope": "boq" + ("(ot)" if r.get("mode") == "ocr_tables" else ""),
                                "id": r["id"], "degradation": r["degradation"],
                                "level": r["level"], "field": f"line{ln['gold_index'] + 1}.{c}",
                                "gold": v["gold"], "pred": v["pred"],
                                "rule_id": ln["method"]})  # fmt: skip
    return out


def md_wrong(ws: list[dict[str, Any]]) -> str:
    if not ws:
        return "No WRONG values (excluding BoQ description text) in this run."
    by: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for w in ws:
        col = w["field"].split(".")[-1]
        by[(w["scope"], w["degradation"], col if w["scope"] == "boq" else w["field"])].append(w)
    out = ["| scope | degradation | field/column | levels | n | example (gold -> predicted) |",
           "|---|---|---|---|---|---|"]  # fmt: skip
    for (scope, deg, fld), items in sorted(by.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        ex = items[0]
        lv = ",".join(sorted({str(i["level"]) for i in items}))
        g = str(ex["gold"]).replace("|", "/")[:50]
        p = str(ex["pred"]).replace("|", "/")[:50]
        out.append(f"| {scope} | {deg} | {fld} | {lv} | {len(items)} | `{ex['id']}`: {g} -> {p} |")
    return "\n".join(out)


# --------------------------------------------------------------------------- Kazakh letters


def kk_count(text: str) -> Counter[str]:
    return Counter(ch for ch in text.lower() if ch in KK_LETTERS)


_GT_CACHE: dict[str, str] = {}


def gt_text(source: str) -> str:
    if source not in _GT_CACHE:
        _GT_CACHE[source] = _read_gt(source)
    return _GT_CACHE[source]


def _read_gt(source: str) -> str:
    pymupdf: Any = importlib.import_module("pymupdf")
    doc = pymupdf.open(SYN / f"{source}.pdf")
    t = "\n".join(p.get_text() for p in doc)
    doc.close()
    return t


def kk_vocab() -> list[str]:
    """Words with Kazakh-specific letters found in the rule/vocabulary sources (read-only scan,
    so it tracks the vocabulary as it changes) plus a few KK keywords without such letters."""
    files = [*sorted((SRC / "extraction" / "rules").glob("*.py")),
             SRC / "document_processing" / "tables" / "vocab.py",
             SRC / "document_processing" / "tables" / "units.py"]  # fmt: skip
    words: set[str] = set()
    for f in files:
        if not f.exists():
            continue
        for w in re.findall(r"[а-яёәғқңөұүһі]+", f.read_text(encoding="utf-8").lower()):
            distinct = {ch for ch in w if ch in KK_LETTERS}
            if len(w) >= 3 and distinct and len(distinct) < 4:
                words.add(w)
    words.update({"тапсырыс", "беруші", "шарт", "бөлім", "жиыны", "ққс", "теңге", "күн"})
    return sorted(words)


def fold(s: str) -> str:
    return s.lower().translate(KK_FOLD)


def kk_analysis(recs: list[dict[str, Any]], sources: list[str]) -> dict[str, Any]:
    vocab = kk_vocab()
    gts = {s: gt_text(s) for s in sources}
    gt_counts = {s: kk_count(gts[s]) for s in sources}
    gt_vocab = {s: [w for w in vocab if w in gts[s].lower()] for s in sources}
    rows: dict[str, dict[str, Any]] = {}
    lost_stats: dict[str, Counter[str]] = defaultdict(Counter)
    runs: Counter[str] = Counter()
    for r in recs:
        s = r["source"]
        if s not in sources:
            continue
        text = "\n".join(r["ocr_text"]).lower()
        oc, gc = kk_count(text), gt_counts[s]
        tot = sum(gc.values())
        recall = sum(min(oc[ch], gc[ch]) for ch in gc) / tot if tot else None
        rel = gt_vocab[s]
        lost = [w for w in rel if w not in text] if r["ocr_pages"] else list(rel)
        folded_text = fold(text)
        recov = [w for w in lost if fold(w) in folded_text]
        key = f"{r['degradation']}|{r['level']}"
        rows.setdefault(key, {})[s] = {
            "kk_letter_recall": None if recall is None else round(recall, 3),
            "kk_letters_gt": tot, "kk_letters_ocr": sum(oc.values()),
            "keywords_relevant": len(rel), "keywords_lost": len(lost),
            "keywords_recoverable_by_folding": len(recov), "lost": lost,
            "ocr_pages": len(r["ocr_pages"]),
        }  # fmt: skip
        runs[s] += 1
        for w in lost:
            lost_stats[s][w] += 1
    # letter-level confusion: which KK letters get lost most (aggregate over runs)
    letter_loss: dict[str, Counter[str]] = defaultdict(Counter)
    for r in recs:
        s = r["source"]
        if s not in sources or not r["ocr_pages"]:
            continue
        oc, gc = kk_count("\n".join(r["ocr_text"]).lower()), gt_counts[s]
        for ch in gc:
            letter_loss[ch]["gt"] += gc[ch]
            letter_loss[ch]["kept"] += min(oc[ch], gc[ch])
    confusion: Counter[str] = Counter()
    for r in recs:
        s = r["source"]
        if s not in sources or not r["ocr_pages"]:
            continue
        otoks = sorted(set(re.findall(r"\w+", "\n".join(r["ocr_text"]).lower())))
        for w in sorted({w for w in re.findall(r"\w+", gts[s].lower()) if kk_count(w)}):
            if w in otoks:
                continue
            for m in difflib.get_close_matches(w, otoks, n=1, cutoff=0.6):
                if len(m) == len(w):
                    for a, b in zip(w, m, strict=True):
                        if a != b and a in KK_LETTERS:
                            confusion[f"{a}->{b}"] += 1
                elif len(m) == len(w) - 1:  # one deletion: count a dropped KK letter
                    sm = difflib.SequenceMatcher(None, w, m)
                    for tag, i1, i2, _, _ in sm.get_opcodes():
                        if tag == "delete" and w[i1:i2] in KK_LETTERS and i2 - i1 == 1:
                            confusion[f"{w[i1:i2]}->(dropped)"] += 1
    retention = {ch: {"gt": v["gt"], "kept": v["kept"]} for ch, v in letter_loss.items()}
    return {
        "vocab_size": len(vocab), "rows": rows,
        "lost_stats": {s: dict(c) for s, c in lost_stats.items()},
        "runs_per_source": dict(runs), "gt_keywords": gt_vocab, "letter_retention": retention,
        "letter_confusion": dict(confusion.most_common(25)),
    }  # fmt: skip


def md_kk(kk: dict[str, Any], sources: list[str]) -> str:
    out = [f"Keyword vocabulary: {kk['vocab_size']} words containing Kazakh-specific letters "
           "scanned from `extraction/rules/*.py`, `tables/vocab.py`, `tables/units.py` at report "
           "time, plus 8 KK words without such letters. A keyword counts only for a fixture whose "
           "ground-truth text layer contains it. 'Lost' = absent from the OCR text (case-folded "
           "substring); 'fold-ok' = would still match after folding әғқңөұүһі -> агкноуухи "
           "on both sides.",
           "", "Letter recall = sum over letters of min(OCR count, GT count) / GT count of the "
           "Kazakh-specific letters (multiset overlap, so spurious letters cannot inflate it).", "",
           "| degradation | level | "
           + " | ".join(f"{s}: letters % / kw lost (fold-ok)" for s in sources) + " |",
           "|---|---|" + "---|" * len(sources)]  # fmt: skip
    keys = sorted(kk["rows"], key=lambda k: order_key((k.split("|")[0], int(k.split("|")[1]))))
    for k in keys:
        cells = []
        for s in sources:
            v = kk["rows"][k].get(s)
            if v is None:
                cells.append("-")
                continue
            lr = "-" if v["kk_letter_recall"] is None else f"{100 * v['kk_letter_recall']:.0f}"
            cells.append(f"{lr} / {v['keywords_lost']}/{v['keywords_relevant']} "
                         f"({v['keywords_recoverable_by_folding']})")  # fmt: skip
        d, lv = k.split("|")
        out.append(f"| {d} | {lv} | " + " | ".join(cells) + " |")
    out += [
        "",
        "Keywords lost most often (number of runs in which the keyword is in the ground "
        "truth but missing from OCR text):",
        "",
    ]
    for s in sources:
        n = kk["runs_per_source"].get(s, 0)
        top = sorted(kk["lost_stats"].get(s, {}).items(), key=lambda kv: -kv[1])[:12]
        out.append(f"- `{s}` ({len(kk['gt_keywords'][s])} relevant keywords, {n} runs): "
                   + (", ".join(f"{w} ({c}/{n})" for w, c in top) or "none lost"))  # fmt: skip
    out += ["", "Retention of each Kazakh letter over all OCR'd runs (kept/GT):", ""]
    for ch, v in sorted(kk["letter_retention"].items()):
        out.append(f"- `{ch}`: {v['kept']}/{v['gt']} ({pct(v['kept'], v['gt'])}%)")
    out += [
        "",
        "Most frequent Kazakh-letter substitutions (GT letter -> OCR char) in near-miss words "
        "(difflib ratio >= 0.6, same length or one dropped letter), all OCR'd runs:",
        "",
    ]
    out.append(", ".join(f"`{k}` x{v}" for k, v in kk["letter_confusion"].items()) or "none")
    return "\n".join(out)


# --------------------------------------------------------------------------- report


def build_report(
    manifest: dict[str, Any],
    recs: list[dict[str, Any]],
    recs_ot: list[dict[str, Any]],
    out_dir: Path,
) -> None:
    sources = sorted({r["source"] for r in recs})
    rows = headline_rows(recs, recs_ot)
    ws = wrong_values([*recs, *recs_ot])
    kk_sources = [s for s in ("contract_kk", "boq_kk_grid", "contract_mixed") if s in sources]
    kk = kk_analysis(recs, kk_sources)
    results = {
        "manifest_seed": manifest["base_seed"], "n_files": len(recs), "headline": rows,
        "wrong_values": ws, "kazakh": kk, "records": [*recs, *recs_ot],
        "environment": {"python": sys.version.split()[0], "workers_note": "see doc"},
    }  # fmt: skip
    (out_dir / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1))
    findings = "_(not written yet)_"
    if DOC.exists():
        m = re.search(f"{re.escape(FINDINGS_BEGIN)}(.*){re.escape(FINDINGS_END)}",
                      DOC.read_text(encoding="utf-8"), re.S)  # fmt: skip
        if m:
            findings = m.group(1).strip()
    n_ok = sum(1 for r in recs if r["status"] == "ok")
    doc = f"""# Scan robustness benchmark

Generated by `backend/scripts/robustness/run_benchmark.py` from `var/robustness/results.json`
({len(recs)} files, {n_ok} processed without a pipeline failure). Numbers below are measurements
of the real product pipeline (PymupdfPipelineRunner, rule-only, Tesseract rus+kaz+eng) on
**synthetic** documents degraded deterministically; they are an optimistic bound for real
scans (clean vector fonts, no real paper texture) and the sample is tiny (see Limitations).
Do not quote a percentage without its denominator.

## Method

1. `make_degraded.py` renders the 6 synthetic goldens (`contract_ru/kk/mixed`,
   `boq_ru_grid/borderless`, `boq_kk_grid`) at 300 dpi, applies ONE degradation at 3 severity
   levels (seeded; seed = sha256(base_seed|source|degradation|level)) and writes an image-only
   PDF (no text layer, so OCR is forced). Control: `clean` = the same 300 dpi image-only render.
   Degradations: dpi (200/150/100, re-render of the vector page), rotation (90/180/270 ccw),
   skew (1/3/7 deg, sign random), blur (gaussian sigma 1/2/3 px @300 dpi), noise_sp (1/3/6 %
   salt-pepper), noise_gauss (sigma 15/30/50), jpeg (q60/30/15), faded (contrast 0.6/0.4/0.25 +
   brightness), illumination (gradient + shadow 30/50/70 %), stamp (blue/purple ring+ticks
   overlapping text, alpha .55/.75/.95), handwriting (3/8/15 pen strokes over text), crop
   (<=3/6/10 % margins cut per side), perspective (corner shift 1/2/3.5 % on a grey background).
2. `run_benchmark.py` runs `PymupdfPipelineRunner.run(pdf, methods=("rule",))` in-process on every
   file. No LLM, no hosted call. Contract fields are compared to the golden JSON through
   `evaluation/normalize.py` (exact canonical equality; `completion_deadline` as parsed dict).
   BoQ item lines are matched with `evaluation/boq_matching.py` (item code, then order) and
   scored per column. Outcomes per field: correct / not_found / **WRONG** (a value that differs
   from gold: worse than not_found because it can reach a user unflagged).
3. Kazakh letters: multiset recall of the letters {KK_LETTERS} in the OCR text versus the source
   PDF's text layer, and the KK rule keywords missing verbatim from the OCR text.

## Reproduce

```bash
cd backend
uv run python scripts/robustness/make_degraded.py          # var/robustness/pdfs + manifest.json
uv run python scripts/robustness/run_benchmark.py --workers 3
```

Requires `tesseract` and `var/tessdata/{{rus,kaz,eng}}.traineddata` (already present, nothing is
downloaded). Per-file results are cached in `var/robustness/results/`; delete to re-run. With
`--workers > 1` the runner sets `OMP_THREAD_LIMIT=1` so timings are not comparable with a
single-worker run.

## Headline (pooled over all fixtures; contract = 7 fields x 3 files, BoQ = items of 3 files)

{md_headline(rows)}

## By language

{md_by_language(recs, recs_ot)}

## WRONG values (non-empty prediction that differs from gold)

{md_wrong(ws)}

## Kazakh letter loss in OCR output

{md_kk(kk, kk_sources)}

## Findings and proposals

{FINDINGS_BEGIN}
{findings}
{FINDINGS_END}

## Limitations

- 3 contract and 3 BoQ fixtures, one seed, one sign for skew: each cell has n = 7 (one contract) or
  4-6 (one BoQ) gold items. Differences of one or two items are noise, not trends.
- Synthetic vector text rasterised cleanly; real scans have texture, bleed-through, compression
  history and different fonts. Treat all rates as upper bounds.
- Degradations are applied one at a time; real scans combine them.
- Metrics are exact-match on canonical forms; BoQ description is compared exactly after
  case/trailing-punctuation folding, so a one-letter OCR slip counts as wrong (description is
  excluded from the WRONG-value list; it is a free-text column).
- Measured on the working tree of 2026-11-11 (extraction rules / table vocabulary were being edited
  concurrently by another change, so the run is not tied to a commit; re-run to refresh).
- Tesseract confidence is engine-native and uncalibrated.
- Timings include pipeline OCR + tables on a shared dev laptop.
"""
    DOC.write_text(doc, encoding="utf-8")
    print(f"wrote {out_dir / 'results.json'} and {DOC}")


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--only", default="", help="comma-separated degradations (default all)")
    ap.add_argument("--sources", default="")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument(
        "--no-ocr-tables",
        action="store_true",
        help="skip the second BoQ pass with QURYLYS_OCR_TABLE_MAX_PAGES=10",
    )
    a = ap.parse_args()
    manifest = json.loads((a.out / "manifest.json").read_text(encoding="utf-8"))
    entries = manifest["entries"]
    if a.only:
        entries = [e for e in entries if e["degradation"] in a.only.split(",") or e["level"] == 0]
    if a.sources:
        entries = [e for e in entries if e["source"] in a.sources.split(",")]
    ot_entries = [] if a.no_ocr_tables else [
        {**e, "_ocr_tables": True} for e in entries if e["doc_type"] == "boq"]  # fmt: skip
    if not a.report_only:
        run_all([*entries, *ot_entries], a.out, a.workers)
    recs: list[dict[str, Any]] = []
    recs_ot: list[dict[str, Any]] = []
    for e in [*entries, *ot_entries]:
        p = a.out / "results" / f"{result_name(e)}.json"
        if p.exists():
            (recs_ot if e.get("_ocr_tables") else recs).append(json.loads(p.read_text("utf-8")))
    if not a.only and not a.sources:
        build_report(manifest, recs, recs_ot, a.out)
    else:
        print("subset run: report skipped (run without --only/--sources or with --report-only)")


if __name__ == "__main__":
    main()
