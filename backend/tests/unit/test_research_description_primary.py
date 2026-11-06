"""BoQ `description` is a primary field (D18/D32): gold completeness per condition at freeze.

Pure in-memory GoldLabel objects (no DB). `description` gold is condition-specific, so it is
required once per (line, condition text) and its exclusion decision must be the same in every
condition (excluded units are removed for all conditions, ANALYSIS_PLAN §1).
"""

import uuid
from datetime import UTC, datetime, timedelta

from qurylys.db.research_models import GoldLabel
from qurylys.research.gold import expected_units, gold_unit_issues

SID = uuid.uuid4()
V_RU, V_KZ = uuid.uuid4(), uuid.uuid4()
VARIANTS = {V_RU: "RU_STANDARD", V_KZ: "KZ_STANDARD"}
T0 = datetime(2026, 11, 6, tzinfo=UTC)
_n = 0


def _lab(field: str, line: str, role: str, vid: uuid.UUID | None, flag: str = "value") -> GoldLabel:
    global _n
    _n += 1
    return GoldLabel(
        id=uuid.uuid4(),
        sample_id=SID,
        sample_variant_id=vid,
        supersedes_id=None,
        field_name=field,
        line_key=line,
        annotator=role,
        role=role,
        raw_value="v",
        canonical_value="v" if flag == "value" else None,
        accepted_forms=None,
        flag=flag,
        created_at=T0 + timedelta(seconds=_n),
    )


def _both(field: str, line: str, vid: uuid.UUID | None, flag: str = "value") -> list[GoldLabel]:
    return [_lab(field, line, "A", vid, flag), _lab(field, line, "B", vid, flag)]


def _invariant_labels() -> list[GoldLabel]:
    out: list[GoldLabel] = []
    for f in ("item_code", "unit", "quantity", "unit_price", "line_total"):
        out += _both(f, "L01", None)
    return out


def test_expected_units_excludes_condition_specific_description() -> None:
    assert expected_units("boq", ["L01"]) == {
        (f, "L01") for f in ("item_code", "unit", "quantity", "unit_price", "line_total")
    }


def test_complete_description_gold_has_no_issues() -> None:
    labels = (
        _invariant_labels() + _both("description", "L01", V_RU) + _both("description", "L01", V_KZ)
    )
    assert gold_unit_issues("boq", labels, ["L01"], VARIANTS) == []


def test_missing_description_in_one_condition_blocks_freeze() -> None:
    labels = _invariant_labels() + _both("description", "L01", V_RU)
    issues = gold_unit_issues("boq", labels, ["L01"], VARIANTS)
    assert issues == [("missing_gold_unit", "no gold labels for description/L01 in KZ_STANDARD")]


def test_description_exclusion_must_match_across_conditions() -> None:
    labels = (
        _invariant_labels()
        + _both("description", "L01", V_RU)
        + _both("description", "L01", V_KZ, flag="ambiguous")
    )
    codes = [c for c, _ in gold_unit_issues("boq", labels, ["L01"], VARIANTS)]
    assert codes == ["description_exclusion_inconsistent"]
    both_excluded = (
        _invariant_labels()
        + _both("description", "L01", V_RU, flag="ambiguous")
        + _both("description", "L01", V_KZ, flag="ambiguous")
    )
    assert gold_unit_issues("boq", both_excluded, ["L01"], VARIANTS) == []


def test_contract_gold_unaffected_by_variants_argument() -> None:
    assert next(c for c, _ in gold_unit_issues("contract", [], [], VARIANTS)) == "missing_gold_unit"
