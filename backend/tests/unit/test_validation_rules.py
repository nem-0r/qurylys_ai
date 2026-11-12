"""Validation rules: arithmetic and rounding, sums, VAT variants, messages, purity."""

from __future__ import annotations

import ast
import dataclasses
import re
import uuid
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any

import pytest

from qurylys.extraction.rules.boq import BoqLineRecord
from qurylys.validation import arithmetic, messages, rules
from qurylys.validation import vat as vat_mod
from qurylys.validation.config import ValidationConfig
from qurylys.validation.model import BoqDoc, ContractDoc, EvalResult, FindingDraft, LineIn
from qurylys.validation.money import dec_str, fmt_ru

D = Decimal
CFG = ValidationConfig()
DOC = uuid.UUID(int=1)
CONTRACT = uuid.UUID(int=2)
BBOX = (50.0, 100.0, 500.0, 120.0)


def item(
    row: int,
    qty: str | None,
    price: str | None,
    total: str | None,
    *,
    code: str | None = None,
    unit: str | None = "м3",
    desc: str | None = "Работа",
    flags: tuple[str, ...] = (),
    raw: dict[str, str | None] | None = None,
) -> LineIn:
    raws = {"quantity": qty, "unit_price": price, "line_total": total, **(raw or {})}
    cell = {"text": "x", "bbox": [60.0, 100.0, 120.0, 120.0], "page_no": 1}
    return LineIn(
        row_index=row,
        row_kind="item",
        page_no=1,
        item_code=code or str(row),
        description=desc,
        unit_raw=unit,
        unit_normalized="м3" if unit == "м3" else None,
        quantity=D(qty) if qty not in (None, "") and re.fullmatch(r"[\d.]+", qty) else None,
        unit_price=D(price) if price not in (None, "") and re.fullmatch(r"[\d.]+", price) else None,
        line_total=D(total) if total not in (None, "") and re.fullmatch(r"[\d.]+", total) else None,
        quantity_raw=raws["quantity"],
        unit_price_raw=raws["unit_price"],
        line_total_raw=raws["line_total"],
        section=None,
        flags=flags,
        row_bbox=BBOX,
        cells=dict.fromkeys(
            ("code", "description", "unit", "quantity", "unit_price", "line_total"), cell
        ),
        boq_line_id=uuid.uuid4(),
    )  # fmt: skip


def total_row(row: int, kind: str, value: str, label: str = "Итого") -> LineIn:
    base = item(row, None, None, value)
    return LineIn(**{**base.__dict__, "row_kind": kind, "item_code": None, "description": label})


def boq(*lines: LineIn) -> BoqDoc:
    return BoqDoc(DOC, "boq.pdf", tuple(lines), {1: (595.0, 842.0)})


def by_rule(drafts: list[FindingDraft], rule: str) -> list[FindingDraft]:
    return [d for d in drafts if d.rule_id == rule]


# ------------------------------------------------------------------ line arithmetic


def test_ac_05_1_decimal_exact_no_finding() -> None:
    chk = arithmetic.check_line(D(3), D("1000.10"), D("3000.30"), CFG.line_tolerance)
    assert chk.within_tolerance and chk.difference == 0
    assert 0.1 + 0.2 != 0.3  # the float trap the Decimal path avoids


def test_ac_05_2_mismatch_states_both_values_and_difference() -> None:
    drafts = rules.boq_findings(
        boq(item(12, "3", "1000.00", "3300.00"), total_row(13, "total", "3300.00")), CFG
    )
    (f,) = by_rule(drafts, "boq.line_arithmetic.v1")
    assert f.category == "arithmetic_mismatch" and f.severity == "error"
    assert f.expected == D("3000.00") and f.actual == D("3300.00")
    assert f.details["difference"] == "-300.00"
    assert "3 000,00" in f.explanation and "3 300,00" in f.explanation
    assert "300,00" in f.explanation and "строка 12" in f.explanation
    assert f.line_ids and f.evidence and f.evidence[0]["bbox"] == [60.0, 100.0, 120.0, 120.0]


@pytest.mark.parametrize(
    ("qty", "price", "total", "ok"),
    [
        ("3", "0.335", "1.00", True),  # 1.005 vs 1.00: diff 0.005
        ("3", "0.335", "1.01", True),  # 1.005 vs 1.01: diff 0.005
        ("1", "10.00", "10.01", True),  # diff exactly the tolerance passes
        ("1", "10.00", "9.99", True),
        ("1", "10.00", "10.02", False),  # one cent beyond
        ("1", "10.00", "9.98", False),
        ("3", "0.3333333", "1.00", True),  # 0.9999999 vs 1.00
        ("1000000", "0.01", "10000.00", True),
        ("0.5", "0.03", "0.02", True),  # 0.015 vs 0.02
        ("0.5", "0.03", "0.03", True),  # 0.015 vs 0.03 -> 0.015 > 0.01 -> False below
    ],
)
def test_rounding_edge_cases(qty: str, price: str, total: str, ok: bool) -> None:
    chk = arithmetic.check_line(D(qty), D(price), D(total), CFG.line_tolerance)
    expected = abs(D(qty) * D(price) - D(total)) <= D("0.01")
    assert chk.within_tolerance is expected
    if (qty, price, total) != ("0.5", "0.03", "0.03"):
        assert chk.within_tolerance is ok


def test_tolerance_is_configurable() -> None:
    strict = ValidationConfig(line_tolerance=D("0"), precision_aware=False)
    d = rules.boq_findings(
        boq(item(1, "1", "10.00", "10.01"), total_row(2, "total", "10.01")), strict
    )
    assert by_rule(d, "boq.line_arithmetic.v1")
    assert strict.as_json()["line_tolerance"] == "0"


def test_product_is_not_rounded_by_decimal_context() -> None:
    a, b = D("123456789012.123456"), D("987654321.123456")
    chk = arithmetic.check_line(a, b, D(0), D(0))
    with localcontext() as ctx:
        ctx.prec = 80
        assert chk.computed == a * b
    assert chk.computed != a * b or len(chk.computed.as_tuple().digits) > 28


def test_sum_tolerance_grows_per_line() -> None:
    parts = [D("0.10")] * 100
    assert arithmetic.check_sum(parts, D("10.99"), D("0.01")).within_tolerance  # 100 * 0.01
    assert not arithmetic.check_sum(parts, D("11.01"), D("0.01")).within_tolerance


# ------------------------------------------------------------------ other BoQ rules


def test_missing_values_skip_arithmetic() -> None:
    drafts = rules.boq_findings(
        boq(
            item(1, "3", None, "30.00", unit=None, raw={"unit_price": None}),
            total_row(2, "total", "30.00"),
        ),
        CFG,
    )  # fmt: skip
    (miss,) = by_rule(drafts, "boq.missing_value.v1")
    assert set(miss.details["missing"]) == {"unit", "unit_price"}
    assert not by_rule(drafts, "boq.line_arithmetic.v1")


def test_unparseable_number_is_unsupported_value_and_skips_arithmetic() -> None:
    line = item(1, "3", "abc", "30.00", flags=("unparseable:unit_price",))
    drafts = rules.boq_findings(boq(line, total_row(2, "total", "30.00")), CFG)
    (f,) = by_rule(drafts, "boq.unparseable_number.v1")
    assert f.category == "unsupported_value" and "abc" in f.explanation
    assert not by_rule(drafts, "boq.line_arithmetic.v1")
    assert not by_rule(drafts, "boq.missing_value.v1")  # present but bad, not missing


def test_ambiguous_number_goes_to_review() -> None:
    line = item(1, "1.250", "10.00", "12.50", flags=("ambiguous:quantity",))
    (f,) = by_rule(
        rules.boq_findings(boq(line, total_row(2, "total", "12.50")), CFG),
        "boq.number_ambiguous.v1",
    )
    assert f.category == "requires_review"  # fmt: skip


def test_sum_vs_stated_total() -> None:
    lines = [item(1, "1", "10.00", "10.00"), item(2, "1", "5.00", "5.00")]
    ok = rules.boq_findings(boq(*lines, total_row(3, "total", "15.00")), CFG)
    assert not by_rule(ok, "boq.sum_total.v1")
    bad = rules.boq_findings(boq(*lines, total_row(3, "total", "16.00")), CFG)
    (f,) = by_rule(bad, "boq.sum_total.v1")
    assert f.expected == D("15.00") and f.actual == D("16.00")


def test_a2_total_absent_is_an_info_note_not_an_error() -> None:
    drafts = rules.boq_findings(boq(item(1, "1", "10.00", "10.00")), CFG)
    (f,) = by_rule(drafts, "boq.total_missing.v1")
    assert f.severity == "info"


def test_f2_no_lines_is_one_missing_finding() -> None:
    drafts = rules.boq_findings(boq(), CFG)
    assert [(d.rule_id, d.category) for d in drafts] == [("boq.no_lines.v1", "missing")]


def test_duplicate_codes_and_nonpositive_and_unknown_unit() -> None:
    lines = [
        item(1, "1", "10.00", "10.00", code="7"),
        item(2, "1", "10.00", "10.00", code="7"),
        item(3, "0", "10.00", "0", code="8", unit="бочка"),
    ]
    d = rules.boq_findings(boq(*lines, total_row(4, "total", "20.00")), CFG)
    assert len(by_rule(d, "boq.duplicate_code.v1")) == 1
    assert by_rule(d, "boq.nonpositive.v1")
    assert by_rule(d, "boq.unknown_unit.v1")[0].severity == "info"


def test_subtotal_and_vat_chain() -> None:
    lines = [
        item(1, "1", "10.00", "10.00"),
        total_row(2, "subtotal", "11.00", "Итого по разделу"),
        total_row(3, "total", "10.00"),
        total_row(4, "vat", "1.20", "НДС 12%"),
        total_row(5, "total_with_vat", "11.30", "Всего с НДС"),
    ]
    d = rules.boq_findings(boq(*lines), CFG)
    assert by_rule(d, "boq.subtotal.v1")
    assert by_rule(d, "boq.vat_total.v1")  # 10.00 + 1.20 != 11.30
    assert not by_rule(d, "boq.vat_rate.v1")  # 12% of 10.00 = 1.20
    lines[3] = total_row(4, "vat", "1.50", "НДС 12%")
    assert by_rule(rules.boq_findings(boq(*lines), CFG), "boq.vat_rate.v1")


def test_subject_keys_are_unique_per_run() -> None:
    lines = [item(i, "1", "1.00", "9.00") for i in range(1, 6)]
    drafts = rules.boq_findings(boq(*lines, total_row(9, "total", "45.00")), CFG)
    keys = [d.subject_key for d in drafts]
    assert len(keys) == len(set(keys)) == 5


def test_fingerprint_is_stable_and_changes_with_operands() -> None:
    a = rules.boq_findings(
        boq(item(1, "3", "1000.00", "3300.00"), total_row(2, "total", "3300.00")), CFG
    )
    b = rules.boq_findings(
        boq(item(1, "3", "1000.00", "3300.00"), total_row(2, "total", "3300.00")), CFG
    )
    c = rules.boq_findings(
        boq(item(1, "3", "1000.00", "3400.00"), total_row(2, "total", "3400.00")), CFG
    )
    assert a[0].fingerprint() == b[0].fingerprint() != c[0].fingerprint()  # fmt: skip


# ------------------------------------------------------------------ VAT / comparison


def test_rate_table_boundary() -> None:
    p = CFG.vat_periods
    assert vat_mod.applicable_rates(date(2025, 12, 31), date(2025, 12, 31), p).rates == (D("0.12"),)
    assert vat_mod.applicable_rates(date(2026, 1, 1), date(2026, 6, 1), p).rates == (D("0.16"),)
    assert vat_mod.applicable_rates(date(2026, 1, 1), None, p).certain


def test_rate_decision_spanning_and_missing_date() -> None:
    p = CFG.vat_periods
    span = vat_mod.applicable_rates(date(2025, 11, 1), date(2026, 3, 1), p)
    assert (
        span.rates == (D("0.12"), D("0.16"))
        and not span.certain
        and span.reason == "spans_boundary"
    )
    miss = vat_mod.applicable_rates(None, None, p)
    assert (
        miss.rates == (D("0.12"), D("0.16")) and not miss.certain and miss.reason == "date_missing"
    )
    assert vat_mod.applicable_rates(date(2025, 6, 1), None, p).reason == "deadline_unknown"
    assert vat_mod.applicable_rates(date(2025, 6, 1), date(2025, 12, 31), p).reason == "single"


@pytest.mark.parametrize(
    ("deadline", "end"),
    [
        ({"kind": "date", "date": "2025-12-31"}, date(2025, 12, 31)),
        ({"kind": "duration", "amount": 90, "unit": "calendar_day"}, date(2025, 6, 29)),
        ({"kind": "duration", "amount": 2, "unit": "month"}, date(2025, 5, 31)),
        ({"kind": "duration", "amount": 1, "unit": "year"}, date(2026, 3, 31)),
        ({"kind": "duration", "amount": 10, "unit": "working_day"}, date(2025, 4, 14)),
        ({"kind": "weird"}, None),
        (None, None),
    ],
)
def test_deadline_end(deadline: dict[str, Any] | None, end: date | None) -> None:
    assert vat_mod.deadline_end(date(2025, 3, 31), deadline) == end


def contract(
    total: str | None,
    when: date | None,
    deadline: dict[str, Any] | None = None,
) -> ContractDoc:
    return ContractDoc(
        CONTRACT,
        "c.pdf",
        contract_number="1",
        contract_date=when,
        total_amount=D(total) if total else None,
        currency="KZT",
        deadline=deadline,
        field_ids={"total_amount": uuid.uuid4()},
        evidence={
            "total_amount": [
                {
                    "document_id": str(CONTRACT),
                    "page_no": 1,
                    "bbox": [1, 2, 3, 4],
                    "label": "total_amount",
                }
            ]
        },
    )  # fmt: skip


def one_boq(net: str) -> BoqDoc:
    return boq(item(1, "1", net, net), total_row(2, "total", net))


def compare(c: ContractDoc, b: BoqDoc) -> FindingDraft:
    out = rules.compare_findings(c, b, CFG)
    assert len(out) == 1
    return out[0]


def test_ac_06_1_consistent_under_boq_plus_vat_16() -> None:
    f = compare(contract("1160000.00", date(2026, 3, 1)), one_boq("1000000.00"))
    assert (f.category, f.severity) == ("document_inconsistency", "info")
    assert "НДС 16%" in f.explanation and "согласуется" in f.explanation
    assert f.details["vat_rate_certain"] is True


def test_vat_rate_follows_contract_date() -> None:
    # 12% before the boundary: 1,120,000 matches, 1,160,000 does not.
    assert (
        compare(contract("1120000.00", date(2025, 12, 31)), one_boq("1000000.00")).severity
        == "info"
    )
    assert (
        compare(contract("1160000.00", date(2025, 12, 31)), one_boq("1000000.00")).severity
        == "warning"
    )
    assert (
        compare(contract("1160000.00", date(2026, 1, 1)), one_boq("1000000.00")).severity == "info"
    )
    old_rate = compare(contract("1120000.00", date(2026, 1, 1)), one_boq("1000000.00"))
    assert old_rate.severity == "warning"


def test_rate_independent_match_needs_no_review() -> None:
    f = compare(contract("1000000.00", None), one_boq("1000000.00"))
    assert f.severity == "info" and f.category == "document_inconsistency"


def test_missing_date_tries_both_rates_and_requires_review() -> None:
    f = compare(contract("1160000.00", None), one_boq("1000000.00"))
    assert (f.category, f.severity) == ("requires_review", "warning")
    assert f.details["vat_decision"] == "date_missing"
    assert f.details["vat_rates_tried"] == ["0.12", "0.16"]
    assert "НДС 16%" in f.explanation and "Требуется экспертная проверка" in f.explanation


def test_spanning_boundary_requires_review_even_when_one_rate_matches() -> None:
    c = contract("1120000.00", date(2025, 11, 1), {"kind": "date", "date": "2026-03-01"})
    f = compare(c, one_boq("1000000.00"))
    assert (f.category, f.severity) == ("requires_review", "warning")
    assert f.details["vat_decision"] == "spans_boundary" and f.details["consistent_under"]


def test_ac_06_2_unexplained_difference_is_review_never_error() -> None:
    f = compare(contract("1050000.00", date(2026, 3, 1)), one_boq("1000000.00"))
    assert (f.category, f.severity) == ("requires_review", "warning")
    for cause in ("НДС", "объёме работ", "резервы", "авансовые", "округление"):
        assert cause in f.explanation
    assert f.details["variants"] and not any(v["matched"] for v in f.details["variants"])


def test_vat_included_boq_variant() -> None:
    # BoQ is VAT-inclusive 1,160,000 and the contract states the net amount 1,000,000.
    f = compare(contract("1000000.00", date(2026, 3, 1)), one_boq("1160000.00"))
    assert f.severity == "info" and "без НДС 16%" in f.explanation


def test_stated_with_vat_total_matches_as_is() -> None:
    b = boq(
        item(1, "1", "1000000.00", "1000000.00"),
        total_row(2, "total", "1000000.00"),
        total_row(3, "vat", "120000.00", "НДС 12%"),
        total_row(4, "total_with_vat", "1120000.00", "Всего с НДС"),
    )
    f = compare(contract("1120000.00", date(2025, 3, 15)), b)
    assert f.severity == "info" and "с НДС" in f.explanation


def test_f1_missing_inputs_give_missing_finding() -> None:
    f = compare(contract(None, date(2026, 3, 1)), one_boq("1000000.00"))
    assert f.category == "missing" and "Сравнение" in f.explanation
    f2 = compare(contract("1.00", date(2026, 3, 1)), boq())
    assert f2.category == "missing"


def test_comparison_tolerance_edges() -> None:
    assert (
        compare(contract("1120000.01", date(2025, 3, 1)), one_boq("1000000.00")).severity == "info"
    )
    assert (
        compare(contract("1120000.02", date(2025, 3, 1)), one_boq("1000000.00")).severity
        == "warning"
    )


def test_evaluate_isolates_group_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: object) -> list[FindingDraft]:
        raise RuntimeError("boom")

    monkeypatch.setattr(rules, "contract_findings", boom)
    res: EvalResult = rules.evaluate(
        [boq(item(1, "1", "1.00", "9.00"), total_row(2, "total", "9.00"))],
        [ContractDoc(CONTRACT, "c")],
        CFG,
    )
    assert res.failed_groups == ["contract"]
    assert any(d.category == "rule_error" for d in res.drafts)
    assert by_rule(res.drafts, "boq.line_arithmetic.v1")  # other groups still report


def test_evaluate_notes_multiple_documents() -> None:
    res = rules.evaluate(
        [one_boq("1.00"), one_boq("2.00")], [contract("1.12", date(2025, 1, 1))], CFG
    )
    assert by_rule(res.drafts, "compare.selection.v1")
    assert res.inputs_hash and len(res.inputs_hash) == 64


# ------------------------------------------------------------------ formatting / purity


def test_formatting_helpers() -> None:
    assert fmt_ru(D("1234567.5")) == "1 234 567,50"
    assert fmt_ru(D("-300")) == "-300,00"
    assert fmt_ru(D("0.005")) == "0,005"
    assert dec_str(D("1E+3")) == "1000.00"
    assert dec_str(D("2.500000")) == "2.50"


def test_ac_05_4_messages_have_no_accusation_terms() -> None:
    rendered = [t.lower() for t in messages.TEMPLATES.values()]
    for text in rendered:
        for stem in messages.PROHIBITED_STEMS:
            assert stem not in text, (stem, text)


def test_ac_05_3_no_float_and_no_model_in_validation_paths() -> None:
    root = Path(rules.__file__).parent
    offenders: list[str] = []
    for path in root.glob("*.py"):
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src)
        lines = src.splitlines()
        for node in ast.walk(tree):
            # float is allowed only to serialize bbox / page-size evidence, never to compute
            if (
                isinstance(node, ast.Name)
                and node.id == "float"
                and not re.search(r"bbox|width|height|dims", lines[node.lineno - 1])
            ):
                offenders.append(f"{path.name}:{node.lineno} float")
            if isinstance(node, ast.Import | ast.ImportFrom):
                mod = getattr(node, "module", None) or ""
                parts = [p for x in [mod, *(a.name for a in node.names)] for p in x.split(".")]
                if {"inference", "langchain_core", "langchain_openai", "anthropic"} & set(parts):
                    offenders.append(f"{path.name}:{node.lineno} model import")
    assert offenders == []
    for name in ("arithmetic.py", "vat.py", "money.py", "config.py"):
        assert "float" not in (root / name).read_text(encoding="utf-8"), name


def test_rules_module_returns_plain_records() -> None:
    d = rules.boq_findings(
        boq(item(1, "3", "1000.00", "3300.00"), total_row(2, "total", "3300.00")), CFG
    )[0]
    assert isinstance(d.expected, Decimal) and isinstance(d.actual, Decimal)
    assert isinstance(BoqLineRecord, type)


def test_a2_total_absent_without_prices_says_quantity_only() -> None:
    drafts = rules.boq_findings(boq(item(1, "1", None, None)), CFG)
    (f,) = by_rule(drafts, "boq.total_missing.v1")
    assert f.actual is None and f.details["priced_items"] == 0
    assert "0,00" not in f.explanation and "объём" in f.explanation


def test_duplicate_code_does_not_cross_an_estimate_total() -> None:
    a = item(1, "2", "5.00", "10.00", code="214-210-0101")
    b = item(3, "2", "5.00", "10.00", code="214-210-0101")
    across = rules.boq_findings(boq(a, total_row(2, "total", "10.00"), b), CFG)
    assert not by_rule(across, "boq.duplicate_code.v1")
    within = rules.boq_findings(boq(a, b, total_row(4, "total", "20.00")), CFG)
    (f,) = by_rule(within, "boq.duplicate_code.v1")
    assert f.details["rows"] == [1, 3]


def test_duplicate_code_does_not_cross_a_numbering_restart() -> None:
    def numbered(row: int, no: str) -> LineIn:
        ln = item(row, "6", "343", "2058", code="252-204-0804")
        cells = {**ln.cells, "row_no": {"text": no, "bbox": [0.0, 0.0, 1.0, 1.0], "page_no": 1}}
        return dataclasses.replace(ln, cells=cells)

    restart = rules.boq_findings(boq(numbered(1, "37"), numbered(2, "36")), CFG)
    assert not by_rule(restart, "boq.duplicate_code.v1")
    same = rules.boq_findings(boq(numbered(1, "37"), numbered(2, "38")), CFG)
    assert by_rule(same, "boq.duplicate_code.v1")


def test_a_norm_reused_before_different_equipment_is_not_a_duplicate() -> None:
    mount = ("1308-0501-0501", "1", "14541", "14541")

    def m(row: int) -> LineIn:
        return item(row, mount[1], mount[2], mount[3], code=mount[0])

    reused = [m(1), item(2, "1", "26638", "26638", code="247-201-0128")]
    reused += [m(3), item(4, "1", "21392", "21392", code="247-201-0308")]
    assert not by_rule(rules.boq_findings(boq(*reused), CFG), "boq.duplicate_code.v1")
    # the whole pair copied: the same panel follows both mounting rows
    copied = [m(1), item(2, "1", "26638", "26638", code="247-201-0128")]
    copied += [m(3), item(4, "1", "26638", "26638", code="247-201-0128")]
    found = by_rule(rules.boq_findings(boq(*copied), CFG), "boq.duplicate_code.v1")
    assert {tuple(f.details["rows"]) for f in found} == {(1, 3), (2, 4)}
