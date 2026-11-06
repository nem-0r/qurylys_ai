"""CSV/manifest export against ANALYSIS_PLAN §9 (column names and order parsed from the spec)."""

import dataclasses
import hashlib
import re
from pathlib import Path

import pytest

from qurylys.evaluation import aggregate, models
from qurylys.evaluation.aggregate import analyze, error_category_table
from qurylys.evaluation.export import COLUMNS, format_cell, write_all, write_csv
from qurylys.evaluation.models import CONDITIONS, AgreementRow, CallRow, FieldScoreRow, SpuriousRow

PLAN = Path(__file__).resolve().parents[3] / "docs" / "ANALYSIS_PLAN.md"


def _spec_columns() -> dict[str, tuple[str, ...]]:
    out: dict[str, tuple[str, ...]] = {}
    for line in PLAN.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\| `([a-z_]+\.csv)` \| (.+) \|$", line)
        if m:
            cols = re.sub(r"`[^`]*`", "", m.group(2).replace("(`__macro__` or field)", ""))
            out[m.group(1)] = tuple(c.strip() for c in cols.split(",") if c.strip())
    return out


def test_columns_equal_spec_document() -> None:
    spec = _spec_columns()
    assert set(spec) == set(COLUMNS)
    for name, cols in spec.items():
        assert COLUMNS[name] == cols, name


@pytest.mark.parametrize(
    ("filename", "cls"),
    [
        ("calls.csv", CallRow),
        ("field_scores.csv", FieldScoreRow),
        ("boq_spurious_lines.csv", SpuriousRow),
        ("agreement.csv", AgreementRow),
        ("doc_condition_accuracy.csv", aggregate.DocConditionRow),
        ("condition_accuracy.csv", aggregate.ConditionAccuracyRow),
        ("contrasts.csv", aggregate.ContrastRow),
        ("error_categories.csv", aggregate.ErrorCategoryRow),
    ],
)
def test_dataclass_field_order_equals_columns(filename: str, cls: type) -> None:
    assert tuple(f.name for f in dataclasses.fields(cls)) == COLUMNS[filename]


def test_format_cell() -> None:
    assert format_cell(None) == ""
    assert format_cell(True) == "true" and format_cell(False) == "false"
    assert format_cell(0.1 + 0.2) == "0.3"
    assert format_cell(-0.0) == "0"
    assert format_cell(1e-7) == "0.0000001"
    assert format_cell(1234567.5) == "1234567.5"  # no thousands separators
    assert format_cell(3) == "3"
    assert format_cell("Құрылыс, «x»") == "Құрылыс, «x»"


def _field_rows() -> list[FieldScoreRow]:
    rows = []
    for d in ("d1", "d2"):
        for k in CONDITIONS:
            for f in ("item_code", "description", "unit", "quantity", "unit_price", "line_total"):
                ok = not (d == "d1" and k == "KZ_V")
                rows.append(
                    FieldScoreRow(
                        f"{d}-{k}",
                        d,
                        "boq",
                        k,
                        "RU",
                        "STANDARD",
                        0,
                        f,
                        "L01",
                        "item_code",
                        "1",
                        False,
                        "1",
                        "1",
                        True,
                        ok,
                        "none" if ok else "incorrect",
                        "1.2.0",
                    )
                )
    return rows


def _write(out: Path) -> dict[str, object]:
    rows = _field_rows()
    res = analyze(rows, bootstrap_seed=77, b=100)
    call = CallRow(
        "E1",
        "cfg",
        "run",
        "final",
        "f" * 64,
        "d1-RU_S",
        1,
        "d1",
        "boq",
        "RU_S",
        "RU",
        "STANDARD",
        0,
        1,
        "ok",
        None,
        "stop",
        10,
        5,
        0.0001,
        20,
        "p" * 64,
        "r" * 64,
    )
    return write_all(
        out,
        calls=[call],
        field_scores=rows,
        analysis=res,
        error_categories=error_category_table(rows),
        spurious=[SpuriousRow("d1-RU_S", "d1", "RU_S", 0, 3, 3, 0)],
        agreement=[AgreementRow("boq", "unit", 10, 9, 0.9, 0.8, 1, 0)],
        freeze_manifest={"seed": 1},
        analysis_code_commit="abc123",
        analysis_plan_path=PLAN,
        generated_at="2026-01-01T00:00:00Z",
    )


def test_write_all_headers_counts_manifest_and_bytes(tmp_path: Path) -> None:
    m = _write(tmp_path / "a")
    for name, cols in COLUMNS.items():
        first = (tmp_path / "a" / name).read_text(encoding="utf-8").splitlines()[0]
        assert first == ",".join(cols)
    counts = m["row_counts"]
    assert isinstance(counts, dict)
    assert counts["calls.csv"] == 1 and counts["field_scores.csv"] == 2 * 6 * 6
    # per variant (ALL, EXCL_INFRA): main = macro + 6 BoQ fields (7 layers); sensitivity
    # (variants ALL_BOQ5, EXCL_INFRA_BOQ5, D32) = macro layer only (1 layer).
    assert counts["doc_condition_accuracy.csv"] == 2 * (2 * 6 * 7 + 2 * 6 * 1)
    assert counts["condition_accuracy.csv"] == 2 * (6 * 7 + 6 * 1)
    assert counts["contrasts.csv"] == 2 * (10 * 7 + 10 * 1)
    versions = m["versions"]
    assert isinstance(versions, dict)
    assert versions["analysis_version"] == "2.0.0" and versions["scoring_version"] == "1.2.0"
    assert m["analysis_plan_sha256"] == hashlib.sha256(PLAN.read_bytes()).hexdigest()
    assert m["generated_at"] == "2026-01-01T00:00:00Z"
    # all files have as many lines as rows + header
    for name, n in counts.items():
        lines = (tmp_path / "a" / name).read_text(encoding="utf-8").splitlines()
        assert len(lines) == n + 1

    _write(tmp_path / "b")  # byte-identical re-run
    for name in [*COLUMNS, "manifest.json"]:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def test_contrast_csv_content(tmp_path: Path) -> None:
    _write(tmp_path)
    text = (tmp_path / "contrasts.csv").read_text(encoding="utf-8")
    line = next(ln for ln in text.splitlines() if ln.startswith("ALL,boq,S2,primary,__macro__,"))
    cells = line.split(",")
    assert cells[8] == "100" and cells[9] == "77"  # B, bootstrap_seed
    assert cells[12] in {"supported", "contradicted", "not_supported"}
    assert "," not in cells[5] and "e" not in cells[5].lower()  # plain '.' decimals
    # d1 KZ_V wrong in every field -> macro KZ_V = 0.5 over 2 docs: S2 = -50 pp
    assert float(cells[5]) == -50.0
    # a secondary contrast carries no decision; the sensitivity row is labelled, undecided
    c2 = next(ln for ln in text.splitlines() if ln.startswith("ALL,boq,C2,secondary,__macro__,"))
    assert c2.split(",")[11:13] == ["", ""]
    sens = next(ln for ln in text.splitlines() if ln.startswith("ALL_BOQ5,boq,S2,sensitivity,"))
    assert sens.split(",")[11:13] == ["", ""]


def test_row_with_wrong_shape_is_refused(tmp_path: Path) -> None:
    @dataclasses.dataclass
    class Bad:
        x: int

    with pytest.raises(ValueError, match="spec columns"):
        write_csv(tmp_path / "x.csv", "agreement.csv", [Bad(1)])


def test_models_condition_helpers() -> None:
    assert models.parse_condition("MIXED_VARIANT") == "MIX_V"
    assert models.parse_condition("RU_STANDARD") == "RU_S"
    assert models.condition_language("MIX_S") == "MIXED"
    assert models.condition_terminology("KZ_V") == "VARIANT"
    with pytest.raises(ValueError):
        models.parse_condition("XX_STANDARD")
