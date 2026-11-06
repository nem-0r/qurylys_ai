"""llmx-v2 role-swap guard and its integration in the stage."""

from __future__ import annotations

import pytest
from test_llmx_stage import mock, page_of

from qurylys.extraction.llm.guard import ROLE_MISMATCH, roles_of
from qurylys.extraction.llm.stage import run_llm_stage

PARTIES = [("customer", "party"), ("contractor", "party")]


def roles(lines: list[str], value: str) -> set[str]:
    return roles_of([page_of(*lines)], value)


@pytest.mark.parametrize(
    ("lines", "value", "expected"),
    [
        (["Заказчик: ТОО «Альфа»", "Подрядчик: ТОО «Бета»"], "ТОО «Альфа»", {"customer"}),
        (["Заказчик: ТОО «Альфа»", "Подрядчик: ТОО «Бета»"], "ТОО «Бета»", {"contractor"}),
        # label on the previous line
        (["Заказчик", "ТОО «Альфа»", "Подрядчик", "ТОО «Бета»"], "ТОО «Бета»", {"contractor"}),
        # "hereinafter" definitions, contractor named first
        (
            ["ТОО «Альфа» (далее — Подрядчик) и ТОО «Бета» (далее — Заказчик) заключили"],
            "ТОО «Бета»",
            {"customer"},
        ),
        (
            ["ТОО «Альфа» (далее — Подрядчик) и ТОО «Бета» (далее — Заказчик) заключили"],
            "ТОО «Альфа»",
            {"contractor"},
        ),
        # Kazakh, reversed organisation order, legal form after the name
        (
            ["Тапсырыс беруші – «Арай» ЖШС", "Мердігер – «Тау» ЖШС"],
            "ЖШС «Тау»",
            {"contractor"},
        ),
        (["Заказчиком выступает ТОО «Альфа»."], "ТОО «Альфа»", {"customer"}),
        # no label near the organisation: no evidence either way
        (["Стороны: ТОО «Альфа», ТОО «Бета»"], "ТОО «Альфа»", set()),
        # the word "Заказчика" in a clause is too far from the org to bind
        (["по заданию Заказчика на объекте", "…" * 30, "ТОО «Альфа»"], "ТОО «Альфа»", set()),
    ],
)
def test_binding_of_organisations_to_role_labels(
    lines: list[str], value: str, expected: set[str]
) -> None:
    assert roles(lines, value) == expected


DOC = ["Заказчик: ТОО «Альфа»", "Подрядчик: ТОО «Бета»"]


def test_swapped_customer_is_rejected_with_role_mismatch() -> None:
    llm = mock({"customer": "ТОО «Бета»"})  # the contractor, returned as customer
    res = run_llm_stage([("customer", "party")], [page_of(*DOC)], llm)
    assert res.fields == []
    assert res.rejected == {"customer": ROLE_MISMATCH}


def test_swapped_contractor_is_rejected_with_role_mismatch() -> None:
    llm = mock({"contractor": "ТОО «Альфа»"})
    res = run_llm_stage([("contractor", "party")], [page_of(*DOC)], llm)
    assert res.rejected == {"contractor": ROLE_MISMATCH}


def test_correct_roles_are_accepted_and_located() -> None:
    llm = mock({"customer": "ТОО «Альфа»", "contractor": "ТОО «Бета»"})
    res = run_llm_stage(PARTIES, [page_of(*DOC)], llm)
    assert {f.field_name for f in res.fields} == {"customer", "contractor"}
    assert all(f.evidence is not None for f in res.fields)
    assert res.rejected == {}


def test_missing_own_label_with_other_label_on_the_value_rejects_the_swap() -> None:
    # the customer label was lost (the dev-eval KK case): the model took the contractor instead
    lines = ["ТОО «Альфа»", "Подрядчик: ТОО «Бета»"]
    res = run_llm_stage(
        [("customer", "party")], [page_of(*lines)], mock({"customer": "ТОО «Бета»"})
    )
    assert res.rejected == {"customer": ROLE_MISMATCH}
    # the unlabelled organisation cannot be disproved: it stays accepted
    res = run_llm_stage(
        [("customer", "party")], [page_of(*lines)], mock({"customer": "ТОО «Альфа»"})
    )
    assert [f.field_name for f in res.fields] == ["customer"]


def test_same_party_for_both_roles_rejects_both() -> None:
    lines = ["Стороны: ТОО «Альфа», ТОО «Бета»"]  # unlabelled: only the identity check applies
    llm = mock({"customer": "ТОО «Альфа»", "contractor": "ТОО «Альфа»"})
    res = run_llm_stage(PARTIES, [page_of(*lines)], llm)
    assert res.fields == []
    assert res.rejected == {"customer": ROLE_MISMATCH, "contractor": ROLE_MISMATCH}


def test_other_fields_survive_a_role_rejection() -> None:
    llm = mock({"customer": "ТОО «Бета»", "currency": "KZT"})
    pages = [page_of(*DOC, "Цена 1000 тенге")]
    res = run_llm_stage([("customer", "party"), ("currency", "currency")], pages, llm)
    assert [f.field_name for f in res.fields] == ["currency"]
    assert res.rejected == {"customer": ROLE_MISMATCH}


def test_stage_normalizes_before_validating_and_records_it() -> None:
    lines = ["Договор от 15.03.2025", "Окончание: до 31.12.2025 г.", "Цена 5 000 теңге"]
    llm = mock({"contract_date": "15.03.2025", "completion_deadline": "до 31.12.2025 г.",
                "currency": "теңге"})  # fmt: skip
    missing = [("contract_date", "date"), ("completion_deadline", "deadline"),
               ("currency", "currency")]  # fmt: skip
    res = run_llm_stage(missing, [page_of(*lines)], llm)
    got = {f.field_name: f.normalized_value for f in res.fields}
    assert got == {
        "contract_date": "2025-03-15",
        "completion_deadline": {"kind": "date", "date": "2025-12-31"},
        "currency": "KZT",
    }
    assert set(res.normalized) == {"contract_date", "completion_deadline", "currency"}
    assert res.rejected == {}


def test_stage_still_rejects_an_invalid_calendar_date() -> None:
    llm = mock({"contract_date": "2025-03-00"})
    res = run_llm_stage([("contract_date", "date")], [page_of("x")], llm)
    assert res.fields == []
    assert res.rejected == {"contract_date": "not_iso_date"}


@pytest.mark.parametrize(("ru_form", "kk_form"), [("ТОО", "ЖШС"), ("АО", "АҚ"), ("ИП", "ЖК")])
def test_equivalent_legal_forms_bind_the_same_organisation(ru_form: str, kk_form: str) -> None:
    assert roles([f"Заказчик: {ru_form} «Строй»"], f"«Строй» {kk_form}") == {"customer"}
    res = run_llm_stage(
        PARTIES,
        [page_of(f"Стороны: {ru_form} «Строй»")],
        mock({"customer": f"{ru_form} «Строй»", "contractor": f"{kk_form} «Строй»"}),
    )
    assert res.fields == []
    assert res.rejected == {"customer": ROLE_MISMATCH, "contractor": ROLE_MISMATCH}


@pytest.mark.parametrize(
    ("customer_form", "contractor_form"), [("ТОО", "АО"), ("ЖШС", "АҚ"), ("ИП", "ТОО")]
)
def test_same_name_different_legal_forms_are_distinct_parties(
    customer_form: str,
    contractor_form: str,
) -> None:
    lines = [f"Заказчик: {customer_form} «Строй»", f"Подрядчик: {contractor_form} «Строй»"]
    customer, contractor = f"{customer_form} «Строй»", f"{contractor_form} «Строй»"
    assert roles(lines, customer) == {"customer"}
    assert roles(lines, contractor) == {"contractor"}
    res = run_llm_stage(
        PARTIES, [page_of(*lines)], mock({"customer": customer, "contractor": contractor})
    )
    assert res.rejected == {}
    assert {f.field_name for f in res.fields} == {"customer", "contractor"}
    assert all(f.evidence is not None for f in res.fields)
    swapped = run_llm_stage(
        [("customer", "party")], [page_of(*lines)], mock({"customer": contractor})
    )
    assert swapped.fields == []
    assert swapped.rejected == {"customer": ROLE_MISMATCH}
