"""Synthetic-only tests for qurylys.research.prep.mixed."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from qurylys.research.prep import (
    AlignmentError,
    build_mixed,
    split_numbered_clauses,
    split_table_rows,
)
from qurylys.research.prep.__main__ import main

RU = """1. Предмет договора
1.1 Подрядчик выполняет работы объемом 35,5 м3.
1.2. Срок работ 30 дней.
2. Оплата
2.1 Стоимость 1 250 000,50 тенге.
продолжение пункта
"""
KK = """1. Шарттың мәні
1.1 Мердігер көлемі 35,5 м3 жұмыстарды орындайды.
1.2. Жұмыс мерзімі 30 күн.
2. Төлем
2.1 Құны 1 250 000,50 теңге.
тармақтың жалғасы
"""


def test_split_numbered_clauses() -> None:
    segs = split_numbered_clauses(RU)
    assert [s.label for s in segs] == ["1", "1.1", "1.2", "2", "2.1"]
    assert segs[-1].text.endswith("продолжение пункта")
    assert "1 250 000,50" in segs[-1].text  # not mistaken for a clause number


def test_rules_and_language_map() -> None:
    ru, kk = split_numbered_clauses(RU), split_numbered_clauses(KK)
    r1 = build_mixed(ru, kk, "alternate_from_ru")
    assert r1.segment_language_map == {"0": "ru", "1": "kk", "2": "ru", "3": "kk", "4": "ru"}
    r2 = build_mixed(ru, kk, "alternate_from_kk")
    assert r2.segment_language_map["0"] == "kk"
    assert r2.segment_language_map["1"] == "ru"
    r3 = build_mixed(ru, kk, "headings_kk_body_ru")
    assert r3.segment_language_map == {"0": "kk", "1": "ru", "2": "ru", "3": "kk", "4": "ru"}
    assert "Шарттың мәні" in r3.text
    assert "Подрядчик выполняет" in r3.text


def test_numeric_tokens_preserved() -> None:
    ru, kk = split_numbered_clauses(RU), split_numbered_clauses(KK)
    for rule in ("alternate_from_ru", "alternate_from_kk", "headings_kk_body_ru"):
        res = build_mixed(ru, kk, rule)
        assert re.findall(r"\d+", res.text) == re.findall(r"\d+", RU)
        assert res.warnings == []


def test_numeric_mismatch_warns() -> None:
    ru = split_numbered_clauses("1. Срок 30 дней.")
    kk = split_numbered_clauses("1. Мерзімі 31 күн.")
    assert build_mixed(ru, kk, "alternate_from_ru").warnings


def test_refuses_count_mismatch() -> None:
    ru = split_numbered_clauses(RU)
    kk = split_numbered_clauses(KK.replace("1.2. Жұмыс мерзімі 30 күн.\n", ""))
    with pytest.raises(AlignmentError, match="count"):
        build_mixed(ru, kk, "alternate_from_ru")


def test_refuses_numbering_mismatch() -> None:
    ru = split_numbered_clauses(RU)
    kk = split_numbered_clauses(KK.replace("1.2.", "1.3."))
    with pytest.raises(AlignmentError, match="numbering"):
        build_mixed(ru, kk, "alternate_from_ru")


def test_unknown_rule() -> None:
    with pytest.raises(ValueError, match="unknown rule"):
        build_mixed([], [], "random")


def test_table_rows() -> None:
    ru = split_table_rows("1 Бетон М300 | м3 | 12\n\n2 Арматура | т | 3\n")
    kk = split_table_rows("1 Бетон М300 | м3 | 12\n2 Арматура | т | 3\n")
    assert [s.label for s in ru] == ["1", "2"]
    res = build_mixed(ru, kk, "alternate_from_ru")
    assert res.segment_language_map == {"0": "ru", "1": "kk"}
    with pytest.raises(AlignmentError):
        build_mixed(ru, split_table_rows("1 Бетон\n3 Арматура\n"), "alternate_from_ru")


def test_cli_mixed(tmp_path: Path) -> None:
    (tmp_path / "ru.txt").write_text(RU, encoding="utf-8")
    (tmp_path / "kk.txt").write_text(KK, encoding="utf-8")
    out = tmp_path / "mixed.txt"
    args = ["mixed", "--ru", str(tmp_path / "ru.txt"), "--kk", str(tmp_path / "kk.txt")]
    assert main([*args, "--rule", "alternate_from_ru", "--out", str(out)]) == 0
    assert out.exists()
    assert (tmp_path / "mixed.txt.segments.json").exists()
    (tmp_path / "kk.txt").write_text("1. Бір ғана\n", encoding="utf-8")
    assert main([*args, "--rule", "alternate_from_ru", "--out", str(tmp_path / "m2.txt")]) == 1
