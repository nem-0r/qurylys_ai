"""Synthetic-only tests for qurylys.research.prep.anonymize."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from qurylys.research.prep import Pseudonymizer
from qurylys.research.prep.__main__ import main

RU = """Договор № 15/2024 от 01.03.2024 г.
Заказчик: ТОО «Альфа Строй», БИН 050340012345, в лице директора Иванова Ивана Ивановича.
Подрядчик: ТОО «Бета», БИН/ИИН: 0803 4001 2346
Адрес: г. Алматы, ул. Абая 10, офис 5
Тел.: +7 (701) 123-45-67, 8 702 765 43 21, e-mail: info@alfa-stroy.kz, сайт https://alfa-stroy.kz/about.
ИИК KZ75125KZT5004100100, БИК KZKOKZKX
Стоимость работ 1 250 000,50 тенге, объем 35,5 м3, шифр ЕНиР 3-12-4.
Директор Иванов И.И.
Подпись: ____________ М.П.
Главный инженер А.Б. Петров
"""

KK = """Шарт № 15/2024 01.03.2024 ж.
Тапсырыс беруші: «Альфа Строй» ЖШС, БСН 050340012345, директоры Иванов Иван Иванович атынан.
Мердігер: «Бета» ЖШС, БСН: 080340012346
Мекенжайы: Алматы қ., Абай к-сі 10, 5 кеңсе
Тел.: 87011234567 емес, +7 701 123 45 67, e-mail: INFO@alfa-stroy.kz
Құны 1 250 000,50 теңге, көлемі 35,5 м3, ЕНиР 3-12-4.
Директор Иванов И.И.
Қолы: Иванов
"""


def _digit_tokens(text: str) -> list[str]:
    return re.findall(r"\d+", text)


def test_detects_categories_ru() -> None:
    p = Pseudonymizer("salt")
    out, repl = p.apply(RU)
    cats = {r.category for r in repl}
    assert {"BIN", "PHONE", "EMAIL", "URL", "IBAN", "BIC", "ADDRESS", "PERSON", "STAMP"} <= cats
    for secret in (
        "050340012345",
        "0803 4001 2346",
        "701) 123-45-67",
        "info@alfa-stroy.kz",
        "https://alfa-stroy.kz",
        "KZ75125KZT5004100100",
        "KZKOKZKX",
        "Абая 10",
        "Иванов",
        "Петров",
        "М.П.",
    ):
        assert secret not in out
    assert "PERSON_A" in out
    assert "000000000001" in out  # BIN placeholder keeps 12 digits
    assert len(re.findall(r"\b0{8}\d{4}\b", out)) == 2


def test_gold_fields_untouched() -> None:
    p = Pseudonymizer("salt")
    out, _ = p.apply(RU)
    for gold in (
        "№ 15/2024",
        "01.03.2024",
        "1 250 000,50",
        "35,5 м3",
        "3-12-4",
        "ТОО «Альфа Строй»",
        "ТОО «Бета»",
    ):
        assert gold in out


def test_numeric_tokens_preserved_excluding_replaced() -> None:
    p = Pseudonymizer("salt")
    out, repl = p.apply(RU)
    kept: list[str] = []
    pos = 0
    for r in repl:
        kept.append(RU[pos : r.start])
        pos = r.end
    kept.append(RU[pos:])
    before = _digit_tokens("".join(kept))
    pseudos = sorted({r.pseudonym for r in repl}, key=len, reverse=True)
    stripped = out
    for ps in pseudos:
        stripped = stripped.replace(ps, "")
    assert _digit_tokens(stripped) == before


def test_consistency_across_versions() -> None:
    p = Pseudonymizer("salt")
    res = p.apply_all({"ru_std": RU, "kk_std": KK})
    ru, kk = res["ru_std"], res["kk_std"]
    assert "ТОО «Альфа Строй»" in ru
    # same BIN / phone / email / person -> same pseudonym in both versions
    for pat in (
        r"\b0{8}\d{4}\b",
        r"\+7000000\d{4}",
        r"email[a-z]+@example\.invalid",
        r"PERSON_[A-Z]+",
    ):
        assert set(re.findall(pat, ru)) & set(re.findall(pat, kk))
    assert re.findall(r"БИН 0+1\b", ru)
    assert "БСН 000000000001" in kk
    # "Иванов Иван Иванович" and "Иванов И.И." are one person
    assert len(p.mapping["PERSON"]) == 2  # Иванов, Петров
    assert "INFO@alfa-stroy.kz" not in kk and "87011234567" not in kk
    assert "Иванов" not in kk.replace("[SIGNATURE]", "")


def test_apply_all_independent_of_dict_order() -> None:
    a = Pseudonymizer("s").apply_all({"ru": RU, "kk": KK})
    b = Pseudonymizer("s").apply_all({"kk": KK, "ru": RU})
    assert a["ru"] == b["ru"]
    assert a["kk"] == b["kk"]


def test_idempotent() -> None:
    p = Pseudonymizer("salt")
    once, _ = p.apply(RU)
    twice, repl2 = p.apply(once)
    assert twice == once
    assert repl2 == []
    fresh_twice, _ = Pseudonymizer("other").apply(once)
    assert fresh_twice == once


def test_orgs_opt_in() -> None:
    text = "Заказчик: ТОО «Альфа Строй». Подрядчик АО «Бета». Далее «Альфа Строй» обязуется."
    off, _ = Pseudonymizer("s").apply(text)
    assert off == text
    p = Pseudonymizer("s", pseudonymize_orgs=True)
    on, _ = p.apply(text)
    assert on == "Заказчик: ORG_A. Подрядчик ORG_B. Далее ORG_A обязуется."
    again, _ = p.apply(on)
    assert again == on


def test_signature_with_date_is_not_touched() -> None:
    text = "Подпись, дата: 01.03.2024\nПодпись: 01.03.2024 Иванова"
    out, _ = Pseudonymizer("s").apply(text)
    assert out == text


def test_no_false_positives_on_plain_numbers() -> None:
    text = "Итого 123456789012 тенге; код 87001234567; 8 шт.; 12.05.2024; п. А.Б. не имя."
    out, repl = Pseudonymizer("s").apply(text)
    # 123456789012 has month digits "34" -> not a plausible BIN; 11-digit run is not a phone
    assert out == text
    assert repl == []


def test_replacement_does_not_leak_original() -> None:
    p = Pseudonymizer("salt")
    _, repl = p.apply("БИН 050340012345")
    dumped = json.dumps([r.model_dump() for r in repl])
    assert "050340012345" not in dumped


def test_mapping_roundtrip_and_report(tmp_path: Path) -> None:
    p = Pseudonymizer("salt")
    p.apply_all({"ru": RU})
    path = tmp_path / "var" / "map.json"
    p.save(path)
    q = Pseudonymizer.load("salt", path)
    assert q.mapping == p.mapping
    out_p, _ = p.apply(KK)
    out_q, _ = q.apply(KK)
    assert out_p == out_q
    rep = p.report()
    assert rep.replacements["BIN"] >= 2
    assert rep.unique_entities["PERSON"] == 2


def test_empty_salt_rejected() -> None:
    with pytest.raises(ValueError):
        Pseudonymizer("")


def test_cli_anonymize(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    src = tmp_path / "in" / "s1"
    src.mkdir(parents=True)
    (src / "ru_standard.txt").write_text(RU, encoding="utf-8")
    (src / "kk_standard.txt").write_text(KK, encoding="utf-8")
    base = ["anonymize", "--in", "in", "--out", "out", "--salt", "x"]
    assert main([*base, "--mapping", "var/map.json"]) == 0
    out_ru = (tmp_path / "out" / "s1" / "ru_standard.txt").read_text("utf-8")
    assert "info@alfa-stroy.kz" not in out_ru
    assert (tmp_path / "var" / "map.json").exists()
    assert main([*base, "--mapping", "map.json"]) == 2


def test_digitless_values_get_digitless_pseudonyms() -> None:
    # e-mail, URL and BIC values without digits must not gain numeric tokens (numeric invariant)
    text = "e-mail: a@b.kz, c@d.kz; сайт https://x.kz/a; БИК KZKOKZKX, БИК HSBKKZKX"
    out, repl = Pseudonymizer("salt").apply(text)
    cats = {r.category for r in repl}
    assert {"EMAIL", "URL", "BIC"} <= cats
    assert _digit_tokens(out) == []
    assert out == Pseudonymizer("salt").apply(out)[0]  # placeholders are not re-pseudonymised
