"""RD 4.1 coverage rule and RD 7 supporting-span rule: pure in-memory checks."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from qurylys.db.research_models import GoldLabel
from qurylys.research.coverage import (
    CoverageRules,
    SampleCoverage,
    coverage_issues,
    coverage_rows,
    format_coverage_table,
)
from qurylys.research.dataset import GoldLabelSpec
from qurylys.research.gold import span_issues

SID = uuid.uuid4()
VID = uuid.uuid4()
TEXT = "Договор № SYN-001 от 2026-01-02. Цена: 5000 KZT."
T0 = datetime(2026, 11, 6, tzinfo=UTC)
_n = 0


def _lab(
    span: str | None = None,
    start: int | None = None,
    end: int | None = None,
    *,
    flag: str = "value",
    role: str = "A",
    vid: uuid.UUID | None = None,
    field: str = "contract_number",
) -> GoldLabel:
    global _n
    _n += 1
    return GoldLabel(
        id=uuid.uuid4(),
        sample_id=SID,
        sample_variant_id=vid,
        supersedes_id=None,
        field_name=field,
        line_key="",
        annotator=role,
        role=role,
        raw_value="v",
        canonical_value="v" if flag == "value" else None,
        accepted_forms=None,
        flag=flag,
        supporting_span=span,
        span_char_start=start,
        span_char_end=end,
        created_at=T0 + timedelta(seconds=_n),
    )


def _codes(labels: list[GoldLabel], base: str | None = TEXT) -> list[str]:
    return [c for c, _ in span_issues(labels, {VID: "вариант " + TEXT}, base)]


# --- supporting spans -------------------------------------------------------------------------


def test_valid_span_with_and_without_offsets() -> None:
    start = TEXT.index("SYN-001")
    assert _codes([_lab("SYN-001", start, start + 7), _lab("5000", role="B")]) == []


def test_missing_span_is_reported_for_every_value_label() -> None:
    assert _codes([_lab(None), _lab("   ", role="B")]) == ["missing_span", "missing_span"]


def test_not_present_and_ambiguous_need_no_span() -> None:
    assert _codes([_lab(flag="not_present"), _lab(flag="ambiguous", role="B")]) == []


def test_span_not_in_text() -> None:
    assert _codes([_lab("SYN-999")]) == ["span_not_in_text"]


def test_offsets_must_point_at_the_span() -> None:
    assert _codes([_lab("SYN-001", 0, 7)]) == ["span_offset_mismatch"]
    assert _codes([_lab("SYN-001", 10_000, 10_007)]) == ["span_offset_mismatch"]
    # right text, off by one
    start = TEXT.index("SYN-001") + 1
    assert _codes([_lab("SYN-001", start, start + 7)]) == ["span_offset_mismatch"]


def test_condition_specific_label_is_checked_against_its_own_text() -> None:
    own = "вариант " + TEXT
    start = own.index("SYN-001")
    assert _codes([_lab("SYN-001", start, start + 7, vid=VID)]) == []
    # offsets valid for the base text are wrong for the variant text (8 chars longer)
    base_start = TEXT.index("SYN-001")
    assert _codes([_lab("SYN-001", base_start, base_start + 7, vid=VID)]) == [
        "span_offset_mismatch"
    ]


def test_superseded_label_is_ignored() -> None:
    old = _lab(None)
    new = _lab("SYN-001")
    new.supersedes_id = old.id
    assert _codes([old, new]) == []


def test_offsets_without_span_rejected_by_manifest_schema() -> None:
    base = {"field_name": "x", "annotator": "a", "role": "A"}
    with pytest.raises(ValidationError):
        GoldLabelSpec(**base, span_char_start=1, span_char_end=3)
    with pytest.raises(ValidationError):
        GoldLabelSpec(**base, supporting_span="ab", span_char_start=1)
    with pytest.raises(ValidationError):
        GoldLabelSpec(**base, supporting_span="ab", span_char_start=3, span_char_end=3)


# --- coverage ---------------------------------------------------------------------------------


def _samples(n_each: int = 6, projects: int = 3, templates: int = 2) -> list[SampleCoverage]:
    return [
        SampleCoverage(f"{dt}{i}", dt, f"P{i % projects}", f"T{i % templates}")
        for dt in ("contract", "boq")
        for i in range(n_each)
    ]


def _codes_cov(samples: list[SampleCoverage], rules: CoverageRules | None = None) -> set[str]:
    return {c for c, _m, _r in coverage_issues(samples, rules)}


def test_good_coverage_has_no_issue() -> None:
    assert coverage_issues(_samples()) == []


def test_fewer_than_three_projects() -> None:
    assert "too_few_projects" in _codes_cov(_samples(projects=2))


def test_template_diversity_per_doc_type() -> None:
    samples = _samples()
    # boq collapses to a single template; contracts are still diverse
    samples = [
        SampleCoverage(
            s.ref, s.doc_type, s.source_project, "T0" if s.doc_type == "boq" else s.template_id
        )
        for s in samples
    ]
    issues = coverage_issues(samples)
    assert [c for c, _m, _r in issues] == ["too_few_templates"]
    assert "boq" in issues[0][1]


def test_project_cap_exceeded_and_configurable() -> None:
    samples = [
        SampleCoverage(f"c{i}", "contract", "P0" if i < 6 else f"P{i}", f"T{i % 2}")
        for i in range(9)
    ]
    assert "project_cap_exceeded" in _codes_cov(samples)
    assert "project_cap_exceeded" not in _codes_cov(samples, CoverageRules(max_per_project=6))


def test_template_cap_exceeded_and_configurable() -> None:
    samples = [
        SampleCoverage(f"c{i}", "contract", f"P{i % 3}", "T0" if i < 11 else "T1")
        for i in range(12)
    ]
    assert "template_cap_exceeded" in _codes_cov(samples)
    assert "template_cap_exceeded" not in _codes_cov(samples, CoverageRules(max_per_template=11))
    assert CoverageRules().max_per_project == 5 and CoverageRules().max_per_template == 10


def test_caps_are_per_doc_type() -> None:
    # 5 contracts + 5 BoQ from one project is within the per-doc-type cap of 5
    samples = [
        SampleCoverage(f"{dt}{i}", dt, "P0", f"T{i % 2}")
        for dt in ("contract", "boq")
        for i in range(5)
    ]
    assert "project_cap_exceeded" not in _codes_cov(samples)


def test_missing_project_or_template() -> None:
    samples = [*_samples(), SampleCoverage("x", "boq", None, " ")]
    assert {"missing_source_project", "missing_template_id"} <= _codes_cov(samples)


def test_coverage_table_lists_projects_by_templates_per_doc_type() -> None:
    rows = coverage_rows(_samples())
    assert sum(r["n"] for r in rows) == 12
    table = format_coverage_table(rows)
    assert "coverage [boq]" in table and "coverage [contract]" in table
    assert "P0" in table and "T1" in table
