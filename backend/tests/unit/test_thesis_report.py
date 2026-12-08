"""Thesis tables generator. All numbers below are FAKE fixture values, not research results."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from qurylys.research.thesis_report import DASH, NOTICE, build_report, main, render_markdown

CONTRACT_F = ["contract_number", "contract_date", "customer", "contractor", "total_amount",
              "completion_deadline"]  # fmt: skip
BOQ_F = ["item_code", "description", "unit", "quantity", "unit_price", "line_total"]
CONDS = ["RU_S", "RU_V", "KZ_S", "KZ_V", "MIX_S", "MIX_V"]


def _w(path: Path, header: list[str], rows: list[list[object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def make_export(d: Path, *, drop: tuple[str, ...] = ()) -> None:
    d.mkdir(parents=True, exist_ok=True)
    # condition_accuracy: macro = 0.8125 (S) / 0.7 (V); fields: S 0.5, V 0.25 except customer
    acc: list[list[object]] = []
    for dt, fields in (("contract", CONTRACT_F), ("boq", BOQ_F)):
        for c in CONDS:
            acc.append(["ALL", dt, c, "__macro__", 15, 0.8125 if c.endswith("S") else 0.7, 0, 1])
            for f in fields:
                v = 0.5 if c.endswith("S") else 0.25
                if f == "customer" and c.endswith("V"):
                    v = {"RU_V": 0.2, "KZ_V": 0.3, "MIX_V": 0.4}[c]  # mean 0.3
                acc.append(["ALL", dt, c, f, 15, v, 0, 1])
    _w(d / "condition_accuracy.csv", ["analysis_variant", "doc_type", "condition", "field_name",
       "n_docs", "accuracy", "ci_low", "ci_high"], acc)  # fmt: skip
    con: list[list[object]] = []
    for dt in ("contract", "boq"):
        for cid, est in (("S1", -11.25), ("S2", -5.0), ("S3", 0.05)):
            con.append(["ALL", dt, cid, "primary", "__macro__", est, est - 4.44, est + 4.46])
            con.append(["EXCL_INFRA", dt, cid, "sensitivity", "__macro__", est + 1, est - 1, 2.0])
        for f in CONTRACT_F if dt == "contract" else BOQ_F:
            con.append(["ALL", dt, "C1", "secondary", f, -20.0, -30.25, -10.05])
    for cid, est in (("S1", -3.0), ("S2", -4.0), ("S3", 1.0)):
        con.append(["ALL_BOQ5", "boq", cid, "sensitivity", "__macro__", est, est - 2, est + 2])
    _w(d / "contrasts.csv", ["analysis_variant", "doc_type", "contrast_id", "family",
       "field_name", "estimate_pp", "ci_low_pp", "ci_high_pp"], con)  # fmt: skip
    err: list[list[object]] = []
    for dt in ("contract", "boq"):
        for c in CONDS:
            wf = 3 if c.endswith("V") else 1
            counts = {"missing": 10, "incorrect": 5, "wrong_field": wf, "hallucinated": 0,
                      "invalid_json": 2, "infra_failure": 1, "none": 79}  # fmt: skip
            for cat, n in counts.items():
                err.append([dt, c, "__all__", cat, n, n / 100, 100])
    _w(d / "error_categories.csv", ["doc_type", "condition", "field_name", "error_category",
       "count", "proportion", "denominator"], err)  # fmt: skip
    cons: list[list[object]] = []
    for dt in ("contract", "boq"):
        for t, share in (("STANDARD", 0.9), ("VARIANT", 0.8444)):
            cons.append([dt, "POOLED", t, 270, 243, share, 0, share, 7])
            cons.append([dt, "RU", t, 90, 80, 0.5, 0, 0.5, 1])  # per-language rows are ignored
    _w(d / "response_consistency.csv", ["doc_type", "language", "terminology", "n_positions",
       "n_consistent", "share", "n_incomplete", "share_inc",
       "n_consistent_all_none"], cons)  # fmt: skip
    _w(d / "calls.csv", ["run_id", "call_id"], [["run-fake-1", "c1"], ["run-fake-1", "c2"]])
    (d / "manifest.json").write_text(
        json.dumps({"freeze_manifest": {"protocol": {"id": "thesis_v1"}}}), encoding="utf-8"
    )
    for name in drop:
        (d / name).unlink()


def _row(md: str, *prefix: str) -> list[str]:
    for line in md.splitlines():
        cells = [c.strip() for c in line.strip("| ").split(" | ")]
        if line.startswith("|") and cells[: len(prefix)] == list(prefix):
            return cells
    raise AssertionError(f"row {prefix} not found")


def test_exact_cells(tmp_path: Path) -> None:
    make_export(tmp_path / "exp")
    rep = build_report(tmp_path / "exp")
    md = render_markdown(rep)
    assert NOTICE in md
    assert "Run id: run-fake-1" in md and "Profile id: thesis_v1" in md
    assert re.search(r"Manifest sha256: [0-9a-f]{64}", md)
    # Table 1: 81.25 -> 81.3 (half up), 0.7 -> 70.0
    assert _row(md, "Contracts", "Russian") == [
        "Contracts", "Russian", "15", "81.3", "70.0", "-11.3", "[-15.7; -6.8]"
    ]  # fmt: skip
    assert _row(md, "Bills of quantities", "Mixed")[5:] == ["0.1", "[-4.4; 4.5]"]
    # Table 2: customer variant = mean(0.2, 0.3, 0.4) = 30.0; others 25.0
    assert _row(md, "Contracts", "Customer") == [
        "Contracts", "Customer", "50.0", "30.0", "-20.0", "[-30.3; -10.1]"
    ]  # fmt: skip
    assert _row(md, "Bills of quantities", "Unit")[2:4] == ["50.0", "25.0"]
    # Table 3: totals over 3 languages: 300 predictions per terminology
    assert _row(md, "Missing")[1:] == ["30 (10.0%)"] * 4
    assert _row(md, "Wrong field")[1:3] == ["3 (1.0%)", "9 (3.0%)"]
    assert "Denominator (Contracts, standard): 300 field predictions" in md
    # Table 4
    assert _row(md, "Russian", "Without service failures")[2:4] == ["-10.3", "[-12.3; 2.0]"]
    assert _row(md, "Kazakh", "Without description field")[2:] == [
        "not applicable", "not applicable", "-4.0", "[-6.0; -2.0]"
    ]  # fmt: skip
    # Table 5
    assert _row(md, "Variant")[1:] == ["84.4", "84.4"]
    assert _row(md, "Standard")[1:] == ["90.0", "90.0"]
    assert "consistent because all three runs were empty: 7" in md
    assert md.rstrip().endswith("None.") and DASH not in "".join(
        line for line in md.splitlines() if line.startswith("|") and "Run" not in line
    )


def test_missing_inputs_render_dash_and_are_listed(tmp_path: Path) -> None:
    make_export(tmp_path / "exp", drop=("response_consistency.csv", "manifest.json", "calls.csv"))
    rep = build_report(tmp_path / "exp")
    md = render_markdown(rep)
    assert _row(md, "Standard")[1:] == [DASH, DASH]
    assert "- file response_consistency.csv" in md
    assert "- manifest.json (sha256, profile id)" in md
    assert "- run id (calls.csv run_id)" in md
    assert "Manifest sha256: —" in md and "Profile id: —" in md
    assert _row(md, "Contracts", "Russian")[3] == "81.3"  # untouched tables still render


def test_missing_cell_inside_table(tmp_path: Path) -> None:
    d = tmp_path / "exp"
    make_export(d)
    rows = list(csv.reader((d / "contrasts.csv").open()))
    kept = [r for r in rows if not (r[0] == "ALL" and r[1] == "boq" and r[2] == "S2")]
    with (d / "contrasts.csv").open("w", newline="") as fh:
        csv.writer(fh).writerows(kept)
    rep = build_report(d)
    md = render_markdown(rep)
    assert _row(md, "Bills of quantities", "Kazakh")[3:] == ["81.3", "70.0", DASH, DASH]
    assert "- Table 1: Bills of quantities / Kazakh" in md
    assert "- Table 4: Kazakh / Main analysis / Bills of quantities" in md


def test_no_number_outside_inputs(tmp_path: Path) -> None:
    d = tmp_path / "exp"
    make_export(d)
    md = render_markdown(build_report(d))
    allowed: set[str] = {
        "30.0",
        "300",
        "9",
        "30",
        "1.0",
        "3.0",
        "10.0",
        "6",
        "2.0",
    }  # derived: sums/means
    for name in ("condition_accuracy.csv", "contrasts.csv", "error_categories.csv",
                 "response_consistency.csv"):  # fmt: skip
        for row in list(csv.reader((d / name).open()))[1:]:
            for cell in row:
                try:
                    x = float(cell)
                except ValueError:
                    continue
                allowed |= {f"{x:.1f}", f"{x * 100:.1f}", f"{x + 0.0001:.1f}", f"{x - 0.0001:.1f}",
                            str(int(x)) if x == int(x) else ""}  # fmt: skip
    allowed |= {"0.1", "81.3"}  # half-up roundings of 0.05 and 81.25
    allowed |= {"-11.3", "-15.7", "-6.8", "-10.3", "-12.3", "-30.3", "-10.1", "-4.4", "4.5"}
    body = "\n".join(
        line for line in md.splitlines() if line.startswith("|") or line.startswith("*Denominator")
    )
    body = body.replace("\\", "").replace("95% CI", "CI")
    for tok in re.findall(r"-?\d+(?:\.\d+)?", body):
        assert tok in allowed or tok.lstrip("-") in allowed, tok


def test_cli_writes_md_and_html(tmp_path: Path, capsys: object) -> None:
    make_export(tmp_path / "exp")
    rc = main([str(tmp_path / "exp"), "--out", str(tmp_path / "out")])
    assert rc == 0
    md = (tmp_path / "out" / "thesis_tables.md").read_text(encoding="utf-8")
    page = (tmp_path / "out" / "thesis_tables.html").read_text(encoding="utf-8")
    assert NOTICE in md and NOTICE in page
    assert page.count("<table") == 5 and "<td>81.3</td>" in page
    assert main([str(tmp_path / "nope"), "--out", str(tmp_path / "o2")]) == 2
