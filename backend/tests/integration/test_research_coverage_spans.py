# ruff: noqa: F811  (the `sf` fixture is re-exported from test_research_pipeline)
"""RD 4.1 coverage / RD 7 supporting spans enforced at dataset validation and freeze (Postgres)."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from test_research_pipeline import (  # noqa: F401  (fixture re-exports)
    PILOT_DIR,
    load_dataset,
    make_synthetic,
    sf,
)

from qurylys.db.research_models import GoldLabel, ResearchDataset
from qurylys.research.cli import main
from qurylys.research.dataset import (
    dataset_content_hash,
    freeze_dataset,
    validate_dataset,
)
from qurylys.research.errors import DatasetValidationError
from qurylys.research.gold import gold_set_sha256

pytestmark = pytest.mark.integration


def _final(tmp: Path, name: str, fn: Any = None) -> Path:
    d = make_synthetic.write_dataset(tmp / name, name, "final", 15, 15, f"SYN-{name.upper()}")
    if fn is not None:
        m = json.loads((d / "manifest.json").read_text())
        fn(m)
        (d / "manifest.json").write_text(json.dumps(m, ensure_ascii=False))
    return d


def _codes(sf: sessionmaker[Session], tmp: Path, name: str, fn: Any = None) -> set[str]:
    ds = load_dataset(sf, _final(tmp, name, fn), freeze=False)
    with sf() as s:
        return {i.code for i in validate_dataset(s, ds).issues}


def _labels(m: dict[str, Any], idx: int = 0) -> list[dict[str, Any]]:
    return m["samples"][idx]["gold_labels"]


def test_generated_final_dataset_is_valid_and_freezes(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    ds = load_dataset(sf, _final(tmp_path, "ok"), freeze=True)
    with sf() as s:
        row = s.get(ResearchDataset, ds)
        assert row is not None and row.frozen_at is not None


def test_missing_span_blocks_freeze(sf: sessionmaker[Session], tmp_path: Path) -> None:
    def drop(m: dict[str, Any]) -> None:
        lab = _labels(m)[0]
        for k in ("supporting_span", "span_char_start", "span_char_end"):
            del lab[k]

    assert _codes(sf, tmp_path, "nospan", drop) == {"missing_span"}
    d = _final(tmp_path, "nospan2", drop)
    ds = load_dataset(sf, d, freeze=False)
    with pytest.raises(DatasetValidationError), sf.begin() as s:
        freeze_dataset(s, ds)


def test_not_present_value_needs_no_span(sf: sessionmaker[Session], tmp_path: Path) -> None:
    def np(m: dict[str, Any]) -> None:
        for lab in _labels(m):
            if lab["field_name"] == "currency":
                lab.update(flag="not_present", raw_value=None, canonical_value=None)
                for k in ("supporting_span", "span_char_start", "span_char_end"):
                    del lab[k]

    assert _codes(sf, tmp_path, "np", np) == set()


def test_span_not_in_text(sf: sessionmaker[Session], tmp_path: Path) -> None:
    def bad(m: dict[str, Any]) -> None:
        lab = _labels(m)[0]
        lab.update(supporting_span="НЕТ ТАКОГО", span_char_start=None, span_char_end=None)

    assert _codes(sf, tmp_path, "nottext", bad) == {"span_not_in_text"}


def test_span_offsets_mismatch(sf: sessionmaker[Session], tmp_path: Path) -> None:
    def bad(m: dict[str, Any]) -> None:
        lab = _labels(m)[0]
        lab["span_char_start"] += 1
        lab["span_char_end"] += 1

    assert _codes(sf, tmp_path, "offs", bad) == {"span_offset_mismatch"}


def test_condition_specific_span_checked_in_its_condition_text(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    def bad(m: dict[str, Any]) -> None:
        boq = next(x for x in m["samples"] if x["doc_type"] == "boq")
        lab = next(x for x in boq["gold_labels"] if x["field_name"] == "description")
        lab.update(supporting_span="отсутствует в тексте", span_char_start=None, span_char_end=None)

    assert _codes(sf, tmp_path, "descspan", bad) == {"span_not_in_text"}


def test_fewer_than_three_projects(sf: sessionmaker[Session], tmp_path: Path) -> None:
    def two(m: dict[str, Any]) -> None:
        for s in m["samples"]:
            s["source_project"] = s["source_project"].replace("PRJ-2", "PRJ-1")

    assert _codes(sf, tmp_path, "twoprj", two) >= {"too_few_projects", "project_cap_exceeded"}


def test_project_cap_and_manifest_override(sf: sessionmaker[Session], tmp_path: Path) -> None:
    def crowd(m: dict[str, Any]) -> None:
        contracts = [s for s in m["samples"] if s["doc_type"] == "contract"]
        for s in contracts[:6]:
            s["source_project"] = "ONE"

    assert "project_cap_exceeded" in _codes(sf, tmp_path, "cap6", crowd)

    def crowd_allowed(m: dict[str, Any]) -> None:
        crowd(m)
        m["coverage_rules"] = {"max_per_project": 6}

    assert _codes(sf, tmp_path, "cap6ok", crowd_allowed) == set()


def test_template_cap_and_diversity(sf: sessionmaker[Session], tmp_path: Path) -> None:
    def one_template(m: dict[str, Any]) -> None:
        for s in m["samples"]:
            if s["doc_type"] == "boq":
                s["template_id"] = "ONLY"

    codes = _codes(sf, tmp_path, "tpl1", one_template)
    assert {"too_few_templates", "template_cap_exceeded"} <= codes

    def tight(m: dict[str, Any]) -> None:
        m["coverage_rules"] = {"max_per_template": 7}  # 8/7 split -> one template over

    assert _codes(sf, tmp_path, "tplcap", tight) == {"template_cap_exceeded"}


def test_missing_project_and_template_on_final(sf: sessionmaker[Session], tmp_path: Path) -> None:
    def strip(m: dict[str, Any]) -> None:
        m["samples"][0].pop("source_project")
        m["samples"][1].pop("template_id")

    assert {"missing_source_project", "missing_template_id"} <= _codes(sf, tmp_path, "miss", strip)


def test_pilot_kind_does_not_need_coverage(sf: sessionmaker[Session]) -> None:
    ds = load_dataset(sf, PILOT_DIR, freeze=False)
    with sf() as s:
        assert validate_dataset(s, ds).ok


def test_span_and_coverage_are_in_hashes(sf: sessionmaker[Session], tmp_path: Path) -> None:
    def ids(name: str, fn: Any = None) -> Any:
        d = shutil.copytree(PILOT_DIR, tmp_path / name)
        m = json.loads((d / "manifest.json").read_text())
        m["name"] = name
        if fn:
            fn(m)
        (d / "manifest.json").write_text(json.dumps(m, ensure_ascii=False))
        return load_dataset(sf, d, freeze=False)

    def other_span(m: dict[str, Any]) -> None:
        lab = _labels(m)[0]
        lab.update(supporting_span="SYN-000", span_char_start=None, span_char_end=None)

    def other_project(m: dict[str, Any]) -> None:
        m["samples"][0]["source_project"] = "ELSEWHERE"

    base, same, span, proj = (
        ids("h-base"),
        ids("h-same"),
        ids("h-span", other_span),
        ids("h-proj", other_project),
    )
    with sf() as s:
        g = {k: gold_set_sha256(s, v) for k, v in (("b", base), ("s", same), ("p", span))}
        c = {k: dataset_content_hash(s, v) for k, v in (("b", base), ("s", same), ("j", proj))}
    assert g["b"] == g["s"] and g["p"] != g["b"]
    assert c["b"] == c["s"] and c["j"] != c["b"]


def test_frozen_dataset_span_and_coverage_columns_are_immutable(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    ds = load_dataset(sf, _final(tmp_path, "imm"), freeze=True)
    with pytest.raises((DBAPIError, IntegrityError)), sf.begin() as s:
        s.execute(update(GoldLabel).values(supporting_span="x"))
    with pytest.raises((DBAPIError, IntegrityError)), sf.begin() as s:
        s.execute(
            text("UPDATE research_sample SET source_project='x' WHERE dataset_id = :d"), {"d": ds}
        )
    with pytest.raises((DBAPIError, IntegrityError)), sf.begin() as s:
        s.execute(text("UPDATE research_dataset SET coverage_rules='{}' WHERE id = :d"), {"d": ds})


def test_db_rejects_half_or_inverted_offsets(sf: sessionmaker[Session]) -> None:
    ds = load_dataset(sf, PILOT_DIR, freeze=False)
    for cols in (
        "supporting_span='a', span_char_start=1, span_char_end=NULL",
        "supporting_span='a', span_char_start=NULL, span_char_end=2",
        "supporting_span='a', span_char_start=3, span_char_end=3",
        "supporting_span=NULL, span_char_start=1, span_char_end=2",
    ):
        with pytest.raises(IntegrityError), sf.begin() as s:
            # labels are append-only: use a fresh INSERT copy instead of UPDATE
            s.execute(
                text(
                    "INSERT INTO gold_label (id, sample_id, field_name, line_key, annotator, role,"
                    " flag, supporting_span, span_char_start, span_char_end) "
                    "SELECT gen_random_uuid(), sample_id, 'x', '', 'a', 'A', 'value',"
                    + cols.replace("supporting_span=", "")
                    .replace(", span_char_start=", ", ")
                    .replace(", span_char_end=", ", ")
                    + " FROM gold_label WHERE sample_id IN "
                    "(SELECT id FROM research_sample WHERE dataset_id = :d) LIMIT 1"
                ),
                {"d": ds},
            )


def test_cli_validate_prints_coverage_table_and_agreement(
    sf: sessionmaker[Session], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    load_dataset(sf, _final(tmp_path, "clival"), freeze=False)
    capsys.readouterr()
    code = main(["validate", "clival"], session_factory=sf)
    captured = capsys.readouterr()
    assert code == 0
    report = json.loads(captured.out)
    assert report["ok"] and sum(r["n"] for r in report["coverage"]) == 30
    assert {r["source_project"] for r in report["coverage"]} == {
        f"SYN-CLIVAL-PRJ-{k}" for k in range(3)
    }
    assert "coverage [contract]" in captured.err and "coverage [boq]" in captured.err
    assert "SYN-CLIVAL-TPL-boq-1" in captured.err
    assert "agreement (A vs B)" in captured.err and "contract_number" in captured.err

    def crowd(m: dict[str, Any]) -> None:
        for smp in m["samples"]:
            smp["source_project"] = "ONE"

    load_dataset(sf, _final(tmp_path, "clibad", crowd), freeze=False)
    assert main(["validate", "clibad"], session_factory=sf) == 1
