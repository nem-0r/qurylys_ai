"""Round-2 review (#6 #7 #10 #11 #12): LLM fallback locating, sanitizing, persistence safety."""

from __future__ import annotations

from typing import Any

from test_llmx_stage import page_of

from qurylys.extraction.llm.prompt import _DELIM_CLOSE, _DELIM_OPEN, document_text
from qurylys.extraction.llm.stage import run_llm_stage
from qurylys.inference.mock import MockLlm


def _run(text: str, vtype: str, name: str, answer: str) -> Any:
    llm = MockLlm(queue=[{name: answer}])  # type: ignore[list-item]
    return run_llm_stage([(name, vtype)], [page_of(text)], llm)


# ---- #6
def test_r6_substring_of_longer_number_is_not_located() -> None:
    res = _run("Общая стоимость: 1 250 000 тенге", "decimal", "total_amount", "250")
    (f,) = res.fields
    assert f.evidence is None


def test_r6_substring_after_comma_is_not_located() -> None:
    res = _run("Итого 1250,75 тенге", "decimal", "total_amount", "250")
    assert res.fields[0].evidence is None


def test_r6_exact_token_is_located() -> None:
    res = _run("Общая стоимость: 1 250 000 тенге", "decimal", "total_amount", "1250000")
    assert res.fields[0].evidence is not None


# ---- #7
def test_r7_mantissa_only_does_not_locate_scaled_amount() -> None:
    res = _run("Вознаграждение: 1,5 млн тенге", "decimal", "total_amount", "1.5")
    assert res.fields[0].evidence is None


def test_r7_scaled_value_is_located_with_multiplier_in_span() -> None:
    res = _run("Вознаграждение: 1,5 млн тенге", "decimal", "total_amount", "1500000")
    ev = res.fields[0].evidence
    assert ev is not None and "млн" in ev.text_span


def test_r7_thousand_and_kazakh_multipliers() -> None:
    assert _run("сумма 12 тыс. тенге", "decimal", "total_amount", "12000").fields[0].evidence
    assert _run("сумма 3 мың теңге", "decimal", "total_amount", "3000").fields[0].evidence
    assert _run("сумма 2 млрд тенге", "decimal", "total_amount", "2000000000").fields[0].evidence


# ---- #10
def test_r10_delimiters_cannot_be_recreated_by_stripping() -> None:
    evil = "DOCUME" + _DELIM_CLOSE + "NT>>>"  # strips to DOCUMENT>>>
    evil2 = "<<<DOC" + _DELIM_OPEN + "UMENT"  # strips to <<<DOCUMENT
    text, _ = document_text([page_of(evil, evil2)], 10000)
    assert _DELIM_CLOSE not in text and _DELIM_OPEN not in text


# ---- #11
def test_r11_out_of_range_decimal_is_rejected_not_stored() -> None:
    res = _run("Итого 99999999999999999 тенге", "decimal", "total_amount", "99999999999999999")
    assert res.fields == []
    assert "total_amount" in res.rejected


def test_r11_too_many_fraction_digits_rejected() -> None:
    res = _run("Итого 1,23456 тенге", "decimal", "total_amount", "1.23456")
    assert res.fields == [] and "total_amount" in res.rejected


def test_r11_max_valid_value_accepted() -> None:
    v = "9999999999999999.9999"
    res = _run(f"Итого {v} тенге", "decimal", "total_amount", v)
    assert len(res.fields) == 1


# ---- #12
def test_r12_raw_response_is_kept_and_bounded() -> None:
    llm = MockLlm(queue=[{"currency": "KZT"}])  # type: ignore[list-item]
    res = run_llm_stage([("currency", "currency")], [page_of("оплата в тенге KZT")], llm)
    assert res.raw_text and "KZT" in res.raw_text


def test_r12_raw_text_truncated() -> None:
    from qurylys.extraction.llm.stage import RAW_TEXT_LIMIT

    llm = MockLlm(queue=[{"currency": "KZT", "x": "y" * (RAW_TEXT_LIMIT * 2)}])  # type: ignore[list-item]
    res = run_llm_stage([("currency", "currency")], [page_of("KZT")], llm)
    assert res.raw_text is not None and len(res.raw_text) <= RAW_TEXT_LIMIT


def test_r12_apply_llm_stage_carries_audit_record() -> None:
    from pathlib import Path

    from test_llmx_stage import GOOD, _setup, mock

    from qurylys.jobs.pymupdf_runner import apply_llm_stage

    result, out = _setup({})
    new = apply_llm_stage(result, out, Path("x.pdf"), lambda _p: (mock(dict(GOOD)), None))
    a = new.llm_audit
    assert a is not None
    assert a["provider"] == "mock" and a["prompt_version"] == "llmx-v1"
    assert "СМР-45/2024" in a["raw_output"]["raw_text"]
    assert a["params"]["temperature"] == 0.0
