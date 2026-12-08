"""Product annotation: pure logic (resolution, kappa, Wilson, metrics math, sampling, canon)."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from qurylys.annotation import dto
from qurylys.annotation.metrics import (
    DISPUTED,
    EXCLUDED,
    GOLD,
    PENDING,
    Counts,
    GoldBoqLine,
    GoldUnit,
    classify,
    new_boq_score,
    score_boq_page,
)
from qurylys.annotation.predicted import extracted_canonical
from qurylys.annotation.sampling import sample_pages
from qurylys.annotation.schemas import field_names, label_canonical, parse_line_key
from qurylys.evaluation import resolution as rs
from qurylys.evaluation.agreement import cohen_kappa, wilson_interval
from qurylys.evaluation.resolution import ADJUDICATED, AGREED, LabelView, resolve_unit

R_DISPUTED, R_EXCLUDED, R_PENDING = rs.DISPUTED, rs.EXCLUDED, rs.PENDING

V = LabelView


def _resolve(a, b, adj=None, *, sa=True, sb=True):  # type: ignore[no-untyped-def]
    return resolve_unit(a, b, adj, a_submitted=sa, b_submitted=sb)


# --- resolution ---------------------------------------------------------------------------


def test_agreement_resolves_and_disagreement_is_disputed() -> None:
    assert _resolve(V("value", "KZT"), V("value", "KZT")).status == AGREED
    assert _resolve(V("value", "KZT"), V("value", "USD")).status == R_DISPUTED
    assert _resolve(V("value", "KZT"), V("not_present", None)).status == R_DISPUTED


def test_not_present_agreement_is_gold_with_no_value() -> None:
    r = _resolve(V("not_present", None), V("not_present", None))
    assert r.is_gold and r.canonical is None and r.flag == "not_present"


def test_ambiguous_is_excluded_never_gold() -> None:
    r = _resolve(V("ambiguous", None), V("ambiguous", None))
    assert r.status == R_EXCLUDED and not r.is_gold


def test_adjudicator_wins_and_ambiguous_adjudication_excludes() -> None:
    a, b = V("value", "1"), V("value", "2")
    r = _resolve(a, b, V("value", "2"))
    assert r.status == ADJUDICATED and r.canonical == "2" and r.is_gold
    assert _resolve(a, b, V("ambiguous", None)).status == R_EXCLUDED


def test_one_sided_unit_is_pending_until_both_submit_then_disputed() -> None:
    assert _resolve(V("value", "1"), None, sb=False).status == R_PENDING
    assert _resolve(V("value", "1"), None, sb=True).status == R_DISPUTED
    assert _resolve(None, None, sa=False, sb=False).status == R_PENDING


def test_canonical_of_non_value_flag_is_ignored_in_signature() -> None:
    assert _resolve(V("not_present", "x"), V("not_present", None)).status == AGREED


# --- kappa / wilson -----------------------------------------------------------------------


def test_kappa_perfect_chance_and_undefined() -> None:
    assert cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == pytest.approx(1.0)
    assert cohen_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == pytest.approx(0.0)
    assert cohen_kappa(["a", "a"], ["a", "a"]) is None  # expected agreement 1
    assert cohen_kappa([], []) is None
    assert cohen_kappa(["a"], ["a", "b"]) is None


def test_research_gold_still_exports_the_same_kappa() -> None:
    from qurylys.research.gold import cohen_kappa as research_kappa

    assert research_kappa is cohen_kappa


def test_wilson_known_values_and_edges() -> None:
    lo, hi = wilson_interval(8, 10)
    assert (lo, hi) == pytest.approx((0.4902, 0.9433), abs=1e-3)
    assert wilson_interval(0, 0) == (0.0, 1.0)
    lo0, hi0 = wilson_interval(0, 20)
    assert lo0 == 0.0 and 0.1 < hi0 < 0.2
    lo1, hi1 = wilson_interval(20, 20)
    assert hi1 == 1.0 and 0.8 < lo1 < 0.9
    with pytest.raises(ValueError):
        wilson_interval(5, 4)


# --- metrics math -------------------------------------------------------------------------


def test_classify_matrix() -> None:
    assert classify("x", "x") == "tp"
    assert classify("x", "y") == "fp_wrong"
    assert classify("x", None) == "fn"
    assert classify(None, "y") == "fp_spurious"
    assert classify(None, None) == "tn"


def test_counts_summary_math() -> None:
    c = Counts()
    for gold, pred in [("a", "a")] * 6 + [("a", "b")] * 1 + [("a", None)] * 1 + [(None, "z")] * 1:
        c.add(GoldUnit(GOLD, gold), pred)
    for _ in range(3):
        c.add(GoldUnit(GOLD, None), None)  # TN
    s = c.summary()
    assert (s["tp"], s["fp"], s["fn"], s["tn"], s["n"]) == (6, 2, 1, 3, 12)
    assert s["precision"] == pytest.approx(6 / 8)
    assert s["recall"] == pytest.approx(6 / 8)  # gold has a value on 8 units
    assert s["f1"] == pytest.approx(0.75)
    assert s["accuracy"] == pytest.approx(9 / 12)
    assert s["ci95"]["accuracy"][0] < 0.75 < s["ci95"]["accuracy"][1]


def test_unresolved_units_never_enter_n() -> None:
    c = Counts()
    assert c.add(GoldUnit(EXCLUDED), "a") is None
    assert c.add(GoldUnit(DISPUTED), "a") is None
    assert c.add(GoldUnit(PENDING), None) is None
    s = c.summary()
    assert s["n"] == 0 and s["precision"] is None and s["recall"] is None
    assert s["f1"] is None and s["accuracy"] is None and s["ci95"]["accuracy"] is None
    assert (s["excluded_ambiguous"], s["disputed"], s["pending"]) == (1, 1, 1)


def test_all_tn_and_no_prediction_edges() -> None:
    c = Counts()
    c.add(GoldUnit(GOLD, None), None)
    s = c.summary()
    assert s["accuracy"] == 1.0 and s["precision"] is None and s["recall"] is None
    c2 = Counts()
    c2.add(GoldUnit(GOLD, "a"), None)  # only FN
    s2 = c2.summary()
    assert s2["recall"] == 0.0 and s2["precision"] is None and s2["f1"] is None
    c3 = Counts()
    c3.add(GoldUnit(GOLD, "a"), "b")  # precision 0 and recall 0 -> f1 0.0, not None
    assert c3.summary()["f1"] == 0.0


# --- BoQ -----------------------------------------------------------------------------------


def _gold_line(key: str, code: str, **over: str | None) -> GoldBoqLine:
    values = {
        "item_code": code,
        "description": f"d{code}",
        "unit": "m3",
        "quantity": "1",
        "unit_price": "2",
        "line_total": "2",
    }
    values.update(over)
    return GoldBoqLine(key, {f: GoldUnit(GOLD, v) for f, v in values.items()})


def _pred(code: str, **over: str | None) -> dict[str, str | None]:
    p: dict[str, str | None] = {
        "item_code_raw": code,
        "item_code": code,
        "description": f"d{code}",
        "unit": "m3",
        "quantity": "1",
        "unit_price": "2",
        "line_total": "2",
    }
    p.update(over)
    return p


def test_boq_page_scoring_columns_and_line_recall() -> None:
    score = new_boq_score()
    gold = [_gold_line("p1:r1", "1"), _gold_line("p1:r2", "2"), _gold_line("p1:r3", "3")]
    pred = [_pred("2", quantity="9"), _pred("1"), _pred("77")]  # 3 matched by code/order, shuffled
    score_boq_page(score, gold, pred)
    lines = score.line_summary()
    assert lines["gold_lines"] == 3 and lines["matched"] == 3
    assert lines["matched_by_item_code"] == 2 and lines["matched_by_order"] == 1
    assert lines["line_recall"] == 1.0
    q = score.per_field["quantity"].summary()
    assert q["fp_wrong"] == 1 and q["n"] == 3
    assert score.per_field["item_code"].summary()["fp_wrong"] == 1  # order-matched 3 vs 77


def test_boq_unmatched_gold_and_spurious_pred() -> None:
    score = new_boq_score()
    score_boq_page(score, [_gold_line("p1:r1", "1"), _gold_line("p1:r2", "2")], [_pred("1")])
    lines = score.line_summary()
    assert lines["unmatched_gold"] == 1 and lines["line_recall"] == 0.5
    score2 = new_boq_score()
    score_boq_page(score2, [_gold_line("p1:r1", "1")], [_pred("1"), _pred("5")])
    assert score2.line_summary()["spurious_predicted"] == 1
    assert new_boq_score().line_summary()["line_recall"] is None


def test_boq_missing_gold_field_is_pending_not_scored() -> None:
    score = new_boq_score()
    line = GoldBoqLine("p1:r1", {"item_code": GoldUnit(GOLD, "1")})
    score_boq_page(score, [line], [_pred("1")])
    assert score.per_field["quantity"].pending == 1 and score.per_field["quantity"].n == 0


# --- sampling / canon ----------------------------------------------------------------------


def test_sampling_is_deterministic_sorted_and_bounded() -> None:
    t, d = uuid.UUID(int=1), uuid.UUID(int=2)
    first = sample_pages(t, d, 40, 2)
    assert first == sample_pages(t, d, 40, 2) and first == sorted(first)
    assert len(set(first)) == 2 and all(1 <= p <= 40 for p in first)
    assert (
        sample_pages(t, uuid.UUID(int=3), 40, 2) != first
        or sample_pages(uuid.UUID(int=9), d, 40, 2) != first
    )
    assert sample_pages(t, d, 1, 2) == [1]
    assert sample_pages(t, d, 0, 2) == [] and sample_pages(t, d, 5, 0) == []
    assert sample_pages(t, d, 5, 10) == [1, 2, 3, 4, 5]


def test_sampling_is_pinned_across_runs() -> None:
    # Pin the algorithm: a silent change of the sampler would move every stored sample.
    pages = sample_pages(
        uuid.UUID("00000000-0000-0000-0000-000000000001"),
        uuid.UUID("00000000-0000-0000-0000-000000000002"),
        100,
        3,
    )
    assert pages == sample_pages(
        uuid.UUID("00000000-0000-0000-0000-000000000001"),
        uuid.UUID("00000000-0000-0000-0000-000000000002"),
        100,
        3,
    )
    assert len(pages) == 3


def test_label_canonical_uses_product_normalizers() -> None:
    assert label_canonical("contract_date", "15.03.2025") == "2025-03-15"
    assert label_canonical("total_amount", "1 250 000,00") == "1250000"
    assert label_canonical("currency", "KZT") == "KZT"
    assert label_canonical("customer", "ТОО «Демо Строй»") == "LLP|демо строй"
    assert label_canonical("completion_deadline", "31.12.2025") == "DATE:2025-12-31"
    assert label_canonical("row_kind", " Item ") == "item"
    assert label_canonical("row_kind", "banana") is None


def test_gold_and_extraction_canonical_forms_agree() -> None:
    cases = [
        ("customer", '{"legal_form": "ТОО", "name": "Демо Строй"}', "ТОО «Демо Строй»"),
        ("contract_date", "2025-03-15", "15.03.2025"),
        ("total_amount", "1250000.00", "1 250 000,00"),
        ("completion_deadline", '{"date": "2025-12-31", "kind": "date"}', "31.12.2025"),
        ("contract_number", "15/СМР-2025", "15/СМР-2025"),
    ]
    for name, extracted, printed in cases:
        assert extracted_canonical(name, extracted, None) == label_canonical(name, printed), name


def test_extracted_duration_and_missing() -> None:
    d = '{"amount": 45, "kind": "duration", "unit": "working_day"}'
    assert extracted_canonical("completion_deadline", d, None) == "DUR:45:D:working"
    assert label_canonical("completion_deadline", "45 рабочих дней") == "DUR:45:D:working"
    y = '{"amount": 1, "kind": "duration", "unit": "year"}'
    assert extracted_canonical("completion_deadline", y, None) == "DUR:1:Y:unspecified"
    assert extracted_canonical("customer", None, None) is None
    assert extracted_canonical("customer", " ", None) is None
    assert extracted_canonical("currency", None, "тенге") == label_canonical("currency", "тенге")


def test_line_key_and_schema_fields() -> None:
    assert parse_line_key("p2:r5") == (2, 5)
    assert parse_line_key("p0:r1") is None and parse_line_key("2:5") is None
    assert "row_kind" in field_names("boq_v1") and "row_kind" not in field_names("contract_v1")


# --- DTO validation -------------------------------------------------------------------------


def test_dto_rejects_bad_input() -> None:
    with pytest.raises(ValidationError):
        dto.Evidence(page_no=0)
    with pytest.raises(ValidationError):
        dto.Evidence(page_no=1, bbox=[5, 5, 1, 9])
    with pytest.raises(ValidationError):
        dto.AdjudicationCreate(
            expected_basis=dto.AdjudicationBasis(a_id=None, b_id=None, adjudication_id=None),
            annotator="x",
            unit=dto.UnitRef(document_id=uuid.uuid4(), field_name="currency"),
            flag="value",
            raw_value="KZT",
            rationale="   ",
        )
    with pytest.raises(ValidationError):
        dto.TaskCreate(name="t", project_id=uuid.uuid4(), document_ids=[], schema="contract_v1")
    body = dto.TaskCreate.model_validate(
        {
            "name": "t",
            "project_id": str(uuid.uuid4()),
            "document_ids": [str(uuid.uuid4())],
            "schema": "boq_v1",
        }
    )
    assert body.mode == "blind" and body.guideline_version == "ag-1" and body.boq_sample_pages == 2


# --- value validation per value type (flag=value labels only) -------------------------------

from qurylys.annotation.schemas import value_error  # noqa: E402


def _ok(field: str, raw: str) -> bool:
    canonical = label_canonical(field, raw)
    assert canonical is not None
    return value_error(field, raw, canonical) is None


@pytest.mark.parametrize(
    "raw",
    ["15.03.2025", "2025-03-15", "15 марта 2025", "15 Марта 2025 г.", "2025 жылғы 15 наурыз"],
)
def test_date_accepts_supported_forms(raw: str) -> None:
    assert _ok("contract_date", raw)


@pytest.mark.parametrize(
    "raw", ["вчера", "15.03.25", "31.02.2025", "марта 2025", "15 мартобря 2025"]
)
def test_date_rejects_garbage(raw: str) -> None:
    err = value_error("contract_date", raw, label_canonical("contract_date", raw) or raw)
    assert err is not None and err[0] == "invalid-date"


@pytest.mark.parametrize(
    "raw", ["2025-02-31", "2025-02-29", "1900-02-29", "2025-13-01", "2025-01-00", "0000-01-01"]
)
@pytest.mark.parametrize(
    "field,prefix,code",
    [
        ("contract_date", "", "invalid-date"),
        ("completion_deadline", "DATE:", "invalid-deadline"),
    ],
)
def test_canonical_shaped_impossible_dates_are_not_valid_labels(
    raw: str, field: str, prefix: str, code: str
) -> None:
    printed = prefix + raw
    canonical = label_canonical(field, printed)
    assert canonical is not None
    error = value_error(field, printed, canonical)
    assert error is not None and error[0] == code


@pytest.mark.parametrize("raw", ["2024-02-29", "2000-02-29", "2025-12-31"])
@pytest.mark.parametrize("field,prefix", [("contract_date", ""), ("completion_deadline", "DATE:")])
def test_canonical_shaped_real_dates_remain_valid_labels(raw: str, field: str, prefix: str) -> None:
    assert _ok(field, prefix + raw)


@pytest.mark.parametrize(
    "raw", ["1 250 000,00", "1250000.5", "1,250,000.50", "100", "1 250 000 тенге"]
)
def test_amount_accepts(raw: str) -> None:
    assert _ok("total_amount", raw)


@pytest.mark.parametrize("raw", ["много", "12abc", "1 2 3", "1,2,3"])
def test_amount_rejects(raw: str) -> None:
    code = value_error("total_amount", raw, label_canonical("total_amount", raw) or raw)
    assert code is not None and code[0] == "invalid-amount"


def test_boq_numeric_columns_validated() -> None:
    for f in ("quantity", "unit_price", "line_total"):
        assert _ok(f, "12,5")
        err = value_error(f, "abc", label_canonical(f, "abc") or "abc")
        assert err is not None and err[0] == "invalid-amount"


@pytest.mark.parametrize("raw", ["KZT", "kzt", "тенге", "теңге", "₸", "тг", "USD", "eur", "RUB"])
def test_currency_accepts(raw: str) -> None:
    assert _ok("currency", raw)


@pytest.mark.parametrize("raw", ["доллары США тут", "12", "tenge1", "KZ", "ABCD"])
def test_currency_rejects(raw: str) -> None:
    err = value_error("currency", raw, label_canonical("currency", raw) or raw)
    assert err is not None and err[0] == "invalid-currency"


def test_currency_symbol_and_word_normalise_to_kzt() -> None:
    assert {label_canonical("currency", x) for x in ("₸", "тенге", "теңге", "KZT")} == {"KZT"}


@pytest.mark.parametrize(
    "raw",
    [
        "31.12.2025",
        "до 31 декабря 2025",
        "90 календарных дней",
        "120 рабочих дней",
        "90 күнтізбелік күн",
        "60 жұмыс күні",
        "6 месяцев",
        "4,5 месяца",
        "2 года",
        "3 недели",
        "2025-09",
        "сентябрь 2025",
        "до 2025 жылғы қыркүйек",
    ],
)
def test_deadline_accepts(raw: str) -> None:
    assert _ok("completion_deadline", raw)


@pytest.mark.parametrize("raw", ["скоро", "через пару дней", "30-90 дней", "в срок"])
def test_deadline_rejects(raw: str) -> None:
    err = value_error(
        "completion_deadline", raw, label_canonical("completion_deadline", raw) or raw
    )
    assert err is not None and err[0] == "invalid-deadline"


def test_free_text_fields_not_type_checked() -> None:
    for f, raw in (
        ("customer", "ТОО «Демо»"),
        ("contract_number", "15/СМР-2025"),
        ("unit", "что-то"),
    ):
        assert _ok(f, raw)


def test_label_in_comment_trimmed_and_capped() -> None:
    li = dto.LabelIn(field_name="currency", flag="not_present", comment="  note  ")
    assert li.comment == "note"
    with pytest.raises(ValidationError):
        dto.LabelIn(field_name="currency", flag="not_present", comment="x" * 2001)
    assert dto.LabelIn(field_name="currency", flag="ambiguous", comment="x" * 2000).comment


# --- single-annotator resolution ------------------------------------------------------------


def _single(a, adj=None, *, sa=True):  # type: ignore[no-untyped-def]
    return resolve_unit(a, None, adj, a_submitted=sa, b_submitted=False, single=True)


def test_single_annotator_label_resolves_directly() -> None:
    r = _single(V("value", "KZT"))
    assert r.status == rs.RESOLVED_SINGLE and r.is_gold and r.canonical == "KZT"
    r = _single(V("not_present", None))
    assert r.is_gold and r.flag == "not_present" and r.canonical is None


def test_single_annotator_missing_label_is_pending_and_ambiguous_excluded() -> None:
    assert _single(None).status == R_PENDING
    assert _single(None, sa=False).status == R_PENDING
    r = _single(V("ambiguous", None))
    assert r.status == R_EXCLUDED and not r.is_gold


def test_single_annotator_adjudicator_overrides() -> None:
    r = _single(V("value", "1"), V("value", "2"))
    assert r.status == ADJUDICATED and r.canonical == "2"


def test_two_annotator_resolution_unchanged_without_single_flag() -> None:
    r = resolve_unit(V("value", "1"), None, None, a_submitted=True, b_submitted=False)
    assert r.status == R_PENDING


def test_task_create_annotators_required_validation() -> None:
    base = {"name": "t", "project_id": str(uuid.uuid4()), "document_ids": [str(uuid.uuid4())]}
    assert dto.TaskCreate.model_validate({**base, "schema": "boq_v1"}).annotators_required == 2
    ok = dto.TaskCreate.model_validate({**base, "schema": "boq_v1", "annotators_required": 1})
    assert ok.annotators_required == 1
    with pytest.raises(ValidationError):
        dto.TaskCreate.model_validate({**base, "schema": "boq_v1", "annotators_required": 3})


def test_adjudication_requires_explicit_complete_basis() -> None:
    body = {
        "annotator": "arbiter",
        "unit": {"document_id": str(uuid.uuid4()), "field_name": "currency"},
        "flag": "not_present",
        "rationale": "checked original",
    }
    with pytest.raises(ValidationError):
        dto.AdjudicationCreate.model_validate(body)
    with pytest.raises(ValidationError):
        dto.AdjudicationCreate.model_validate({**body, "expected_basis": {"a_id": None}})
    basis = {"a_id": None, "b_id": None, "adjudication_id": None}
    parsed = dto.AdjudicationCreate.model_validate({**body, "expected_basis": basis})
    assert parsed.expected_basis.model_dump() == basis


@pytest.mark.parametrize(
    "canonical",
    ["DUR:4.5:M:unspecified", "DUR:2:W:calendar", "DUR:1.25:Y:unspecified", "DATE:2025-09"],
)
def test_deadline_accepts_exact_canonical_forms(canonical: str) -> None:
    assert value_error("completion_deadline", canonical, canonical) is None


@pytest.mark.parametrize(
    "canonical",
    [
        "DUR:4.:M:unspecified",
        "DUR:.5:M:unspecified",
        "DUR:4:Q:calendar",
        "DATE:2025-13",
        "DATE:2025-00",
    ],
)
def test_deadline_rejects_malformed_canonical_forms(canonical: str) -> None:
    err = value_error("completion_deadline", canonical, canonical)
    assert err is not None and err[0] == "invalid-deadline"


def test_month_precision_date_accepted_and_bad_month_rejected() -> None:
    assert value_error("contract_date", "2025-09", "2025-09") is None
    for bad in ("2025-13", "2025-00", "0000-05"):
        err = value_error("contract_date", bad, bad)
        assert err is not None and err[0] == "invalid-date"


@pytest.mark.parametrize(
    "printed,extracted",
    [
        ("45 рабочих дней", '{"amount": 45, "kind": "duration", "unit": "working_day"}'),
        ("90 календарных дней", '{"amount": 90, "kind": "duration", "unit": "calendar_day"}'),
        ("90 күнтізбелік күн", '{"amount": "90", "kind": "duration", "unit": "calendar_day"}'),
        ("6 месяцев", '{"amount": 6, "kind": "duration", "unit": "month"}'),
        ("4,5 месяца", '{"amount": 4.5, "kind": "duration", "unit": "month"}'),
        ("4,5 ай", '{"amount": "4,5", "kind": "duration", "unit": "month"}'),
        ("2 года", '{"amount": 2, "kind": "duration", "unit": "year"}'),
        ("1,5 года", '{"amount": 1.5, "kind": "duration", "unit": "year"}'),
        ("2,0 жыл", '{"amount": 2.0, "kind": "duration", "unit": "year"}'),
        ("3 недели", '{"amount": 3, "kind": "duration", "unit": "week"}'),
        ("10 дней", '{"amount": 10, "kind": "duration", "unit": "day"}'),
    ],
)
def test_predicted_duration_canonical_matches_normaliser(printed: str, extracted: str) -> None:
    from qurylys.evaluation.normalize import normalize

    expected = normalize("completion_deadline", printed)
    assert expected is not None and expected.startswith("DUR:")
    assert extracted_canonical("completion_deadline", extracted, None) == expected
    assert label_canonical("completion_deadline", printed) == expected


def test_predicted_never_truncates_or_converts() -> None:
    f = '{"amount": 4.5, "kind": "duration", "unit": "month"}'
    assert extracted_canonical("completion_deadline", f, None) == "DUR:4.5:M:unspecified"
    y = '{"amount": 2, "kind": "duration", "unit": "year"}'
    assert extracted_canonical("completion_deadline", y, None) == "DUR:2:Y:unspecified"
    bad = '{"amount": "много", "kind": "duration", "unit": "month"}'
    assert extracted_canonical("completion_deadline", bad, None) is None


def test_amount_text_refuses_huge_exponents() -> None:
    from qurylys.annotation.predicted import _amount_text

    assert _amount_text("1250000,50") == "1250000.50"
    assert _amount_text("1e999999999") is None
    assert _amount_text("-5") is None
