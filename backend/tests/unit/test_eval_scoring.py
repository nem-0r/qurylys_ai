"""Scoring and error-category precedence (RESEARCH_DESIGN §10, §9)."""

from qurylys.evaluation.models import (
    BoqGold,
    CallInput,
    ContractGold,
    GoldLine,
    GoldValue,
)
from qurylys.evaluation.normalize import normalize
from qurylys.evaluation.scoring import (
    ERROR_PRECEDENCE,
    SCORING_VERSION,
    ErrorCategory,
    parse_output,
    score_boq,
    score_contract,
    scoring_sha256,
)

# Synthetic, clearly fake input text (RU) for grounding.
TEXT = (
    "Договор № Т-17/2 от 15.03.2025. ТОО «Тест-Заказчик» (Заказчик) и ТОО «Тест-Подрядчик» "
    "(Подрядчик). Цена договора 1 160 000,00 тенге. Срок: 90 календарных дней. "
    "Также упомянута сумма 2 500 000,00 и дата 01.01.2024."
)

GOLD = ContractGold(
    {
        "contract_number": GoldValue("T-17/2"),
        "contract_date": GoldValue("2025-03-15"),
        "customer": GoldValue("LLP|тест-заказчик"),
        "contractor": GoldValue("LLP|тест-подрядчик"),
        "total_amount": GoldValue("1160000"),
        "currency": GoldValue("KZT"),
        "completion_deadline": GoldValue(None),  # NOT_PRESENT
    }
)
GOOD = {
    "contract_number": "№ Т-17/2",  # Cyrillic Т
    "contract_date": "15.03.2025",
    "customer": "ТОО Тест-Заказчик",
    "contractor": "Тест-Подрядчик ТОО",
    "total_amount": "1 160 000,00",
    "currency": "тенге",
    "completion_deadline": None,
}


def _by_field(score):  # type: ignore[no-untyped-def]
    return {u.field_name: u for u in score.units}


def test_precedence_constant_matches_spec_table() -> None:
    assert [c.value for c in ERROR_PRECEDENCE] == [
        "infra_failure",
        "invalid_json",
        "none",
        "missing",
        "wrong_field",
        "hallucinated",
        "incorrect",
    ]
    assert SCORING_VERSION and len(scoring_sha256()) == 64


def test_all_correct_including_not_present_null() -> None:
    s = _by_field(score_contract(GOLD, CallInput(contract=GOOD), TEXT))
    assert all(u.is_correct and u.error_category is ErrorCategory.NONE for u in s.values())
    assert s["completion_deadline"].gold_not_present
    assert s["contract_number"].predicted_canonical == "T-17/2"
    assert s["contract_number"].grounded is True


def test_infra_failure_every_unit() -> None:
    sc = score_contract(GOLD, CallInput(failure="infra"), TEXT)
    assert len(sc.units) == 7
    assert {u.error_category for u in sc.units} == {ErrorCategory.INFRA_FAILURE}
    assert not any(u.is_correct for u in sc.units)  # even NOT_PRESENT unit scores 0


def test_invalid_json_every_unit() -> None:
    for raw in ["not json", "[1, 2]", '"str"', '{"a": ', ""]:
        call = parse_output("contract", raw)
        assert call.failure == "invalid_json", raw
        sc = score_contract(GOLD, call, TEXT)
        assert {u.error_category for u in sc.units} == {ErrorCategory.INVALID_JSON}
        assert len(sc.units) == 7


def test_boq_schema_requires_lines_container() -> None:
    assert parse_output("boq", '{"lines": [{"item_code": "1"}]}').boq_lines is not None
    for raw in ['{"items": []}', '{"lines": "x"}', '{"lines": [1]}', "[]"]:
        assert parse_output("boq", raw).failure == "invalid_json", raw


def test_missing_absent_null_and_empty() -> None:
    pred = dict(GOOD)
    del pred["currency"]
    pred["contract_date"] = None
    pred["total_amount"] = "   "
    s = _by_field(score_contract(GOLD, CallInput(contract=pred), TEXT))
    for f in ("currency", "contract_date", "total_amount"):
        assert s[f].error_category is ErrorCategory.MISSING, f
        assert s[f].predicted_canonical is None and s[f].grounded is None


def test_wrong_field_contractor_in_customer_slot() -> None:
    pred = dict(GOOD, customer="ТОО «Тест-Подрядчик»")
    u = _by_field(score_contract(GOLD, CallInput(contract=pred), TEXT))["customer"]
    assert u.error_category is ErrorCategory.WRONG_FIELD and not u.is_correct


def test_wrong_field_beats_hallucinated() -> None:
    # value equals another field's gold but is absent from this text -> still wrong_field
    text = "совсем другой текст"
    pred = dict(GOOD, contract_date="1160000")  # equals total_amount gold
    sc = _by_field(score_contract(GOLD, CallInput(contract=pred), text))
    assert sc["contract_date"].grounded is False
    assert sc["contract_date"].error_category is ErrorCategory.WRONG_FIELD


def test_hallucinated_when_not_in_text() -> None:
    pred = dict(GOOD, total_amount="9 999 999", contract_date="2030-12-31")
    s = _by_field(score_contract(GOLD, CallInput(contract=pred), TEXT))
    assert s["total_amount"].error_category is ErrorCategory.HALLUCINATED
    assert s["total_amount"].grounded is False
    assert s["contract_date"].error_category is ErrorCategory.HALLUCINATED


def test_incorrect_when_grounded_but_wrong() -> None:
    pred = dict(GOOD, total_amount="2 500 000,00", contract_date="01.01.2024")
    s = _by_field(score_contract(GOLD, CallInput(contract=pred), TEXT))
    assert s["total_amount"].error_category is ErrorCategory.INCORRECT
    assert s["total_amount"].grounded is True
    assert s["contract_date"].error_category is ErrorCategory.INCORRECT


def test_value_given_for_not_present_gold() -> None:
    grounded = dict(GOOD, completion_deadline="90 календарных дней")
    u = _by_field(score_contract(GOLD, CallInput(contract=grounded), TEXT))["completion_deadline"]
    assert u.error_category is ErrorCategory.INCORRECT and u.grounded is True
    ungrounded = dict(GOOD, completion_deadline="120 календарных дней")
    u2 = _by_field(score_contract(GOLD, CallInput(contract=ungrounded), TEXT))[
        "completion_deadline"
    ]
    assert u2.error_category is ErrorCategory.HALLUCINATED


def test_none_takes_precedence_over_grounding() -> None:
    # correct value that is not in the input text is still correct (row 3 before row 6)
    s = _by_field(score_contract(GOLD, CallInput(contract=GOOD), "пустой текст"))
    assert s["total_amount"].is_correct and s["total_amount"].grounded is False


def test_party_accepted_forms_8_3() -> None:
    gold = ContractGold({"customer": GoldValue("LLP|құрылыс", accepted=("LLP|курылыс",))})
    for name in ("ТОО «Құрылыс»", "ЖШС Курылыс"):
        s = score_contract(gold, CallInput(contract={"customer": name}), "Құрылыс Курылыс")
        assert s.units[0].is_correct
    s = score_contract(gold, CallInput(contract={"customer": "ТОО Куркылыс"}), "Құрылыс")
    assert not s.units[0].is_correct


def test_excluded_gold_unit_not_scored() -> None:
    gold = ContractGold({"currency": GoldValue("KZT", excluded=True), "customer": GoldValue("|x")})
    s = score_contract(gold, CallInput(contract={}), "")
    assert [u.field_name for u in s.units] == ["customer"]


def test_unit_and_numbers_grounding() -> None:
    gold = BoqGold((GoldLine("L01", {"item_code": GoldValue("1"), "unit": GoldValue("m3")}),))
    text = "1 Бетон м³ 12,5 3 000"
    call = CallInput(boq_lines=({"item_code": "1", "unit": "текше метр"},))
    s = score_boq(gold, call, text)
    assert s.units[1].is_correct
    call2 = CallInput(boq_lines=({"item_code": "1", "unit": "т"},))
    u = score_boq(gold, call2, text).units[1]
    assert u.error_category is ErrorCategory.HALLUCINATED  # 't' never occurs in the text


# --- BoQ ---------------------------------------------------------------------------------

BOQ_GOLD = BoqGold(
    tuple(
        GoldLine(
            f"L0{i}",
            {
                "item_code": GoldValue(str(i)),
                "unit": GoldValue("m3"),
                "quantity": GoldValue(str(10 * i)),
                "unit_price": GoldValue("100"),
                "line_total": GoldValue(str(1000 * i)),
            },
        )
        for i in (1, 2, 3)
    )
)
BOQ_TEXT = "1 м3 10 100 1000 2 м3 20 100 2000 3 м3 30 100 3000 4 м3 40 100 4000"


def _pl(i: int, **over: object) -> dict[str, object]:
    d: dict[str, object] = {
        "item_code": str(i),
        "unit": "м3",
        "quantity": 10 * i,
        "unit_price": 100,
        "line_total": 1000 * i,
    }
    d.update(over)
    return d


def test_boq_perfect_and_reordered() -> None:
    s = score_boq(BOQ_GOLD, CallInput(boq_lines=(_pl(3), _pl(1), _pl(2))), BOQ_TEXT)
    assert all(u.is_correct for u in s.units) and len(s.units) == 15
    assert {u.match_method for u in s.units} == {"item_code"}
    assert (s.n_pred_lines, s.n_matched, s.n_spurious) == (3, 3, 0)


def test_boq_dropped_line_all_fields_missing() -> None:
    s = score_boq(BOQ_GOLD, CallInput(boq_lines=(_pl(1), _pl(3))), BOQ_TEXT)
    l02 = [u for u in s.units if u.line_key == "L02"]
    assert len(l02) == 5
    assert {u.error_category for u in l02} == {ErrorCategory.MISSING}
    assert {u.match_method for u in l02} == {"unmatched"}
    assert sum(u.is_correct for u in s.units) == 10  # denominator stays 15


def test_boq_spurious_counted_and_denominator_unchanged() -> None:
    s = score_boq(BOQ_GOLD, CallInput(boq_lines=(_pl(1), _pl(2), _pl(3), _pl(4))), BOQ_TEXT)
    assert (s.n_pred_lines, s.n_matched, s.n_spurious) == (4, 3, 1)
    assert len(s.units) == 15 and all(u.is_correct for u in s.units)


def test_boq_merged_lines_and_order_fallback() -> None:
    # codes lost -> pass 2 pairs by position; quantity of line 2 wrong but grounded
    lines = (_pl(1, item_code=None), _pl(2, item_code=None, quantity=30), _pl(3, item_code=""))
    s = score_boq(BOQ_GOLD, CallInput(boq_lines=lines), BOQ_TEXT)
    by = {(u.line_key, u.field_name): u for u in s.units}
    assert by[("L01", "item_code")].error_category is ErrorCategory.MISSING
    assert by[("L02", "quantity")].error_category is ErrorCategory.INCORRECT
    assert {u.match_method for u in s.units} == {"order"}


def test_boq_wrong_field_within_same_line() -> None:
    # quantity value placed in unit_price: 10 equals this line's quantity gold
    s = score_boq(BOQ_GOLD, CallInput(boq_lines=(_pl(1, unit_price=10), _pl(2), _pl(3))), BOQ_TEXT)
    u = next(x for x in s.units if x.line_key == "L01" and x.field_name == "unit_price")
    assert u.error_category is ErrorCategory.WRONG_FIELD


def test_boq_infra_and_invalid_cover_all_units() -> None:
    for kind, cat in (
        ("infra", ErrorCategory.INFRA_FAILURE),
        ("invalid_json", ErrorCategory.INVALID_JSON),
    ):
        s = score_boq(BOQ_GOLD, CallInput(failure=kind), BOQ_TEXT)  # type: ignore[arg-type]
        assert len(s.units) == 15 and {u.error_category for u in s.units} == {cat}


def test_normalised_prediction_consistent_with_gold() -> None:
    assert normalize("quantity", 10) == "10"
