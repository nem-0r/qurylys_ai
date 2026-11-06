"""Regression tests for the Codex research review (evaluation package findings).

Each test reproduces the reviewer's failure scenario (CODEX_REVIEW_research.md #N).
"""

import json

import pytest

from qurylys.evaluation import codehash
from qurylys.evaluation.aggregate import analyze, build_stratum_table
from qurylys.evaluation.models import CONDITIONS, MACRO, ContractGold, FieldScoreRow, GoldValue
from qurylys.evaluation.normalize import NORMALIZATION_VERSION, normalization_sha256, normalize
from qurylys.evaluation.schema import unsupported_keywords, validate_instance
from qurylys.evaluation.scoring import (
    SCORING_VERSION,
    ErrorCategory,
    parse_output,
    score_contract,
    scoring_sha256,
)
from qurylys.research.prompts import build_output_schema

SCHEMA = build_output_schema()


# --- #5 schema-invalid values never score correct -----------------------------------------


def test_review5_array_value_violates_frozen_schema_and_invalidates_call() -> None:
    raw = '{"contract_date": ["2025-03-15"]}'
    call = parse_output("contract", raw, SCHEMA["contract"])
    assert call.failure == "invalid_json"
    gold = ContractGold({"contract_date": GoldValue("2025-03-15")})
    (unit,) = score_contract(gold, call, "15.03.2025").units
    assert unit.error_category is ErrorCategory.INVALID_JSON and not unit.is_correct


def test_review5_boq_line_with_object_field_is_schema_error() -> None:
    raw = '{"lines": [{"item_code": {"x": 1}}]}'
    assert parse_output("boq", raw, SCHEMA["boq"]).failure == "invalid_json"
    assert parse_output("boq", '{"lines": [{"item_code": "1"}]}', SCHEMA["boq"]).failure is None


def test_review5_minimal_schema_validator_semantics() -> None:
    s = SCHEMA["boq"]
    assert validate_instance(s, {"lines": []}) == []
    assert validate_instance(s, {}) != []  # required container missing
    assert validate_instance(s, {"lines": "x"}) != []
    assert unsupported_keywords(s) == []
    assert unsupported_keywords({"type": "object", "patternProperties": {}}) == [
        "patternProperties"
    ]


# --- #12 JSON floats are never silently rounded ---------------------------------------------


def test_review12_float_literal_is_scored_from_token_text() -> None:
    gold = ContractGold({"total_amount": GoldValue("1160000")})
    numeric = {"type": "object", "properties": {"total_amount": {"type": ["number", "null"]}}}
    call = parse_output("contract", '{"total_amount": 1160000.00000000001}', numeric)
    assert call.failure is None
    (unit,) = score_contract(gold, call, "Цена 1160000.00000000001").units
    assert not unit.is_correct
    assert unit.predicted_canonical == "1160000.00000000001"
    exact = parse_output("contract", '{"total_amount": 1160000.00}', numeric)
    (ok,) = score_contract(gold, exact, "Цена 1160000").units
    assert ok.is_correct


def test_review12_non_finite_constants_are_invalid_json() -> None:
    assert parse_output("contract", '{"total_amount": NaN}').failure == "invalid_json"


# --- #11 deadline semantics ------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        "30–90 календарных дней",
        "30-90 календарных дней",
        "90 дней после 15.03.2025",
        "до 15.03.2025, но не более 90 дней",
    ],
)
def test_review11_ranges_and_date_plus_duration_are_not_scalar(raw: str) -> None:
    out = normalize("completion_deadline", raw)
    assert out not in ("DUR:90:D:calendar", "DUR:90:D:unspecified", "DATE:2025-03-15")


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("90 (девяносто) календарных дней", "DUR:90:D:calendar"),
        ("90 күнтізбелік күн", "DUR:90:D:calendar"),
        ("90 календарных дней с даты подписания договора", "DUR:90:D:calendar"),
        ("15.03.2025", "DATE:2025-03-15"),
        ("до 15.03.2025", "DATE:2025-03-15"),
        ("90 calendar days", "DUR:90:D:calendar"),  # the prompt's own example form
        ("60 working days", "DUR:60:D:working"),
        ("DUR:90:D:calendar", "DUR:90:D:calendar"),
    ],
)
def test_review11_permitted_complete_forms_still_normalise(raw: str, want: str) -> None:
    assert normalize("completion_deadline", raw) == want


def test_review11_contract_date_with_foreign_digits_is_not_a_date() -> None:
    assert normalize("contract_date", "15.03.2025 № 12") != "2025-03-15"
    assert normalize("contract_date", "«15» марта 2025 г.") == "2025-03-15"


def test_review11_13_versions_bumped() -> None:
    assert NORMALIZATION_VERSION == "1.3.0"
    assert SCORING_VERSION == "1.1.0"


# --- #13 accepted party-name cores ----------------------------------------------------------


def test_review13_accepted_core_with_matching_legal_form_is_correct() -> None:
    gold = ContractGold({"customer": GoldValue("LLP|курылыс", ("құрылыс",))})
    call = parse_output("contract", json.dumps({"customer": "ТОО Құрылыс"}), SCHEMA["contract"])
    (unit,) = score_contract(gold, call, "ТОО «Курылыс» ... ЖШС «Құрылыс»").units
    assert unit.is_correct, unit


def test_review13_accepted_core_with_wrong_legal_form_is_rejected() -> None:
    gold = ContractGold({"customer": GoldValue("LLP|курылыс", ("құрылыс",))})
    call = parse_output("contract", json.dumps({"customer": "АО Құрылыс"}), SCHEMA["contract"])
    (unit,) = score_contract(gold, call, "ТОО «Курылыс» АО").units
    assert not unit.is_correct


# --- #3 code hashes --------------------------------------------------------------------------


def test_review3_hashes_cover_source_code() -> None:
    files = codehash.evaluation_code_files()
    names = set(files)
    for must in (
        "qurylys/evaluation/normalize.py",
        "qurylys/evaluation/scoring.py",
        "qurylys/evaluation/aggregate.py",
        "qurylys/evaluation/bootstrap.py",
        "qurylys/research/prompts/v1.py",
        "qurylys/research/prompts/schemas.py",
    ):
        assert must in names, must
    assert all(len(h) == 64 for h in files.values())
    # the rule-table hashes now include the source of the modules that apply the tables
    norm_src = codehash.source_sha256("qurylys/evaluation/normalize.py")
    assert norm_src == files["qurylys/evaluation/normalize.py"]
    assert len(normalization_sha256()) == 64 and len(scoring_sha256()) == 64


def test_review3_normalization_hash_changes_when_source_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = normalization_sha256()
    real = codehash.source_sha256

    def fake(rel: str) -> str:
        return "0" * 64 if rel.endswith("normalize.py") else real(rel)

    monkeypatch.setattr(codehash, "source_sha256", fake)
    assert normalization_sha256() != before


# --- #14 / #15 aggregation ------------------------------------------------------------------


def _row(doc: str, cond: str, rep: int, field: str, ok: bool, line: str = "") -> FieldScoreRow:
    return FieldScoreRow(
        f"{doc}-{cond}-{rep}", doc, "contract", cond, "RU", "STANDARD", rep, field, line,
        "n/a", "x", False, "x", "x", True, ok, "none" if ok else "incorrect", "1.0.0",
    )  # fmt: skip


def _full(docs: tuple[str, ...], reps: int, fields: tuple[str, ...]) -> list[FieldScoreRow]:
    return [
        _row(d, k, r, f, True)
        for d in docs
        for k in CONDITIONS
        for r in range(reps)
        for f in fields
    ]


def test_review14_field_excluded_for_one_excerpt_does_not_stop_analysis() -> None:
    rows = [
        r
        for r in _full(("d1", "d2"), 2, ("a", "b"))
        if not (r.sample_id == "d1" and r.field_name == "b")
    ]
    expected = {("contract", "d1"): {"a": 1, "b": 0}, ("contract", "d2"): {"a": 1, "b": 1}}
    t = build_stratum_table(
        rows, "contract", "ALL", ("a", "b"), expected_units=expected, repetitions=2
    )
    assert t.M[0].tolist() == [1.0] * 6  # macro over the eligible field only
    res = analyze(
        rows, 1, 100, fields={"contract": ("a", "b")}, variants=("ALL",),
        expected_units=expected, repetitions=2,
    )  # fmt: skip
    (b_ru,) = [r for r in res.condition_accuracy if (r.condition, r.field_name) == ("RU_S", "b")]
    assert b_ru.n_docs == 1  # only the excerpt with eligible b units


def test_review15_all_fails_loudly_when_a_repetition_is_missing() -> None:
    rows = _full(("d1", "d2"), 3, ("a",))
    rows = [
        r for r in rows if not (r.sample_id == "d1" and r.condition == "RU_S" and r.repetition == 2)
    ]
    with pytest.raises(ValueError, match=r"repetition|incomplete"):
        build_stratum_table(rows, "contract", "ALL", ("a",))
    # even if the same repetition is missing everywhere, the planned count catches it
    rows2 = [r for r in _full(("d1",), 3, ("a",)) if r.repetition != 2]
    with pytest.raises(ValueError, match=r"repetition|incomplete"):
        build_stratum_table(rows2, "contract", "ALL", ("a",), repetitions=3)


def test_review15_missing_units_of_a_call_fail_loudly() -> None:
    rows = _full(("d1",), 2, ("a",)) + [
        _row("d1", k, r, "b", True, line)
        for k in CONDITIONS
        for r in range(2)
        for line in ("L1", "L2")
    ]
    rows = [
        r
        for r in rows
        if not (r.field_name == "b" and r.condition == "KZ_S" and r.line_key == "L2")
    ]
    with pytest.raises(ValueError, match="units"):
        build_stratum_table(rows, "contract", "ALL", ("a", "b"))
    assert MACRO
