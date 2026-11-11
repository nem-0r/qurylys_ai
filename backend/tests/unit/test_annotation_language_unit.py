"""Language breakdown helpers: page classification thresholds, evidence page choice, merging."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from qurylys.annotation import language
from qurylys.annotation.metrics import (
    GOLD,
    PENDING,
    Counts,
    GoldBoqLine,
    GoldUnit,
    new_boq_score,
    score_boq_page,
)
from qurylys.annotation.scoring import (
    _field_metrics,
    _merge_boq,
    _merge_counts,
    evidence_page,
)
from qurylys.retrieval.chunking import detect_language

RU = "Настоящий договор заключен между заказчиком и подрядчиком о выполнении работ " * 3
# 100 Cyrillic letters: n Kazakh-only letters among them
BASE = "а" * 100


def kk_share(n: int) -> str:
    return "ә" * n + "а" * (100 - n)


def test_classify_thresholds() -> None:
    assert language.classify_page(RU) == "ru"
    assert language.classify_page(kk_share(1)) == "ru"  # 1% < 1.5%
    assert language.classify_page(kk_share(2)) == "kk"  # 2% >= 1.5%
    assert language.classify_page(kk_share(15) + "а" * 0) == "kk"
    assert language.classify_page("ә" * 3 + "а" * 197) == "kk"  # exactly 1.5%
    assert language.classify_page("ә" * 2 + "а" * 198) == "ru"  # 1.0%


def test_classify_minimum_letters_and_non_cyrillic() -> None:
    assert language.classify_page("әәә") == "und"  # < 20 Cyrillic letters
    assert language.classify_page("") == "und"
    assert language.classify_page("Contract No. 15 dated 2025-03-15, total 1 250 000 KZT") == "und"


def test_bilingual_page_is_kk_once_share_crosses_threshold() -> None:
    letters = sum(c.isalpha() for c in RU)
    just_below = RU + "ә" * (int(0.015 * letters) - 1)
    crossed = RU + "ә" * (int(0.015 * letters) + 3)
    assert language.classify_page(just_below) == "ru"
    assert language.classify_page(crossed) == "kk"


def test_rule_description_matches_constants() -> None:
    rule = language.rule_description()
    assert rule["version"] == language.PAGE_LANGUAGE_RULE_VERSION
    assert rule["kk_letter_share_threshold"] == 0.015
    assert rule["min_cyrillic_letters"] == 20
    assert rule["no_evidence_page"] == "und"


def test_document_language_bucket() -> None:
    assert [language.document_language_bucket(x) for x in ("ru", "kk", "mixed")] == [
        "ru",
        "kk",
        "mixed",
    ]
    assert language.document_language_bucket("unknown") == "und"
    assert language.document_language_bucket(None) == "und"


def label(page: int | None) -> Any:
    return SimpleNamespace(evidence_page_no=page)


def test_evidence_page_priority_adjudicator_then_a_then_b() -> None:
    def info(adj: Any, a: Any, b: Any) -> Any:
        return SimpleNamespace(adjudication=adj, a=a, b=b)

    assert evidence_page(info(label(3), label(1), label(2))) == 3
    assert evidence_page(info(None, label(1), label(2))) == 1
    assert evidence_page(info(None, label(None), label(2))) == 2
    assert evidence_page(info(None, None, None)) is None
    assert evidence_page(info(label(None), label(None), None)) is None


def test_merge_counts_and_group_totals_equal() -> None:
    parts = [Counts(), Counts()]
    whole = Counts()
    pairs = [
        (GoldUnit(GOLD, "1"), "1"),
        (GoldUnit(GOLD, "2"), "3"),
        (GoldUnit(GOLD, None), "x"),
        (GoldUnit(GOLD, None), None),
        (GoldUnit(GOLD, "4"), None),
        (GoldUnit(PENDING), None),
    ]
    for i, (unit, pred) in enumerate(pairs):
        parts[i % 2].add(unit, pred)
        whole.add(unit, pred)
    merged = Counts()
    for p in parts:
        _merge_counts(merged, p)
    assert merged.summary() == whole.summary()
    assert merged.n == 5 and merged.pending == 1


def test_field_metrics_order_follows_canonical_order() -> None:
    fields = {"b": Counts(), "a": Counts(), "extra": Counts()}
    assert list(_field_metrics(fields, ("a", "b"))) == ["a", "b", "extra"]


def test_boq_observer_and_merge_equal_direct_scoring() -> None:
    gold = [
        GoldBoqLine("p1:r1", {"item_code": GoldUnit(GOLD, "1"), "quantity": GoldUnit(GOLD, "2")}),
        GoldBoqLine("p1:r2", {"item_code": GoldUnit(GOLD, "2"), "quantity": GoldUnit(PENDING)}),
    ]
    pred = [
        {"item_code_raw": "1", "item_code": "1", "quantity": "2"},
        {"item_code_raw": "2", "item_code": "2", "quantity": "9"},
    ]
    direct = new_boq_score()
    score_boq_page(direct, gold, pred)
    seen: list[tuple[str, str]] = []
    via = new_boq_score()
    score_boq_page(via, gold, pred, lambda lk, f, u, p: seen.append((lk, f)))
    assert ("p1:r1", "quantity") in seen and ("p1:r2", "quantity") in seen
    merged = new_boq_score()
    _merge_boq(merged, via)
    assert merged.line_summary() == direct.line_summary()
    assert {f: c.summary() for f, c in merged.per_field.items()} == {
        f: c.summary() for f, c in direct.per_field.items()
    }


def test_parity_with_retrieval_detect_language() -> None:
    samples = [
        RU,
        BASE,
        kk_share(1),
        kk_share(2),
        "ә" * 3 + "а" * 197,
        "ә" * 2 + "а" * 198,
        "әәә",
        "",
        "Contract No. 15, total 1 250 000 KZT",
        "Осы шарт тапсырыс беруші мен мердігер арасында жасалды. " * 2,
        "Ё" * 10 + "ё" * 10,
    ]
    for text in samples:
        assert language.classify_page(text) == detect_language(text), text[:30]
