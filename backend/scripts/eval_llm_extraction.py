# ruff: noqa: RUF001
"""Real-model eval of the LLM extraction fallback, no DB or API (synthetic data only).

    uv run python scripts/eval_llm_extraction.py --set dev|heldout|all --out rows.json

dev      the three synthetic contracts, one field made unreachable for the rules at a time
         (label or value redacted with PyMuPDF), the LLM is asked only what the rules missed.
heldout  12 NEW synthetic contracts (other layouts and phrasings than datasets/synthetic),
         generated here with golden values; the LLM is asked for all 7 fields (fabrication
         is measured too: two documents state no currency / no deadline, gold is None).

Per (document, field) unit: filled / null / rejected(reason), correct vs gold, located or not.
"wrong_accepted" = filled but not equal to gold (the dangerous category).
Latency is wall-clock around one provider call; it is inflated when Ollama is shared.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pymupdf

from qurylys.core.config import Settings
from qurylys.document_processing import pipeline
from qurylys.extraction.llm.resolve import default_provider_factory
from qurylys.extraction.llm.stage import run_llm_stage
from qurylys.inference.budget import InMemoryLedger
from qurylys.jobs.pymupdf_runner import _page_texts, adapt

REPO = Path(__file__).resolve().parents[2]
SYN = REPO / "datasets" / "synthetic"
FONTS = [
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
TYPES = {
    "contract_number": "string",
    "contract_date": "date",
    "customer": "party",
    "contractor": "party",
    "total_amount": "decimal",
    "currency": "currency",
    "completion_deadline": "deadline",
}

# ---------------------------------------------------------------- dev: redaction probes
RED: dict[str, dict[str, list[str]]] = {
    "contract_ru": {
        "contract_number": ["№"], "contract_date": ["«15»"],
        "customer": ["Заказчик:", "«Заказчик»"], "contractor": ["Подрядчик:", "«Подрядчик»"],
        "total_amount": ["Общая стоимость работ составляет"], "currency": ["тенге"],
        "completion_deadline": ["Срок выполнения работ:"],
    },
    "contract_kk": {
        "contract_number": ["№"], "contract_date": ["«15»"],
        "customer": ["Тапсырыс беруші:", "«Тапсырыс беруші»"],
        "contractor": ["Мердігер:", "«Мердігер»"],
        "total_amount": ["Жұмыстардың жалпы құны"], "currency": ["теңге"],
        "completion_deadline": ["Жұмыстарды орындау мерзімі:"],
    },
    "contract_mixed": {
        "contract_number": ["№"], "contract_date": ["15.03.2025"],
        "customer": ["Заказчик", "Тапсырыс беруші"], "contractor": ["Подрядчик", "Мердігер"],
        "total_amount": ["Общая стоимость договора / Шарт бағасы:"], "currency": ["тенге"],
        "completion_deadline": ["Срок выполнения работ / Орындау мерзімі:"],
    },
}  # fmt: skip


def _party(form: str, name: str) -> dict[str, str]:
    return {"legal_form": form, "name": name}


def _dur(n: int, unit: str) -> dict[str, Any]:
    return {"kind": "duration", "amount": n, "unit": unit}


def _dl(iso: str) -> dict[str, Any]:
    return {"kind": "date", "date": iso}


# ---------------------------------------------------------------- held-out documents
# Each: id, lang, text (rendered into one page), gold. Names/numbers are invented.
HELDOUT: list[dict[str, Any]] = [
    {
        "id": "h01_ru_contractor_first", "lang": "ru",
        "text": (
            "Договор строительного подряда № 7-П/2025\n"
            "г. Караганда, 12 июня 2025 года\n\n"
            "ТОО «Альфа Монтаж Групп» (далее — Подрядчик) и ТОО «Север Девелопмент» "
            "(далее — Заказчик) заключили настоящий договор.\n"
            "Цена Договора определена сторонами в размере 48 750 000 (сорок восемь миллионов "
            "семьсот пятьдесят тысяч) тенге.\n"
            "Подрядчик обязан завершить все работы не позднее 30 ноября 2025 года.\n"
        ),
        "gold": {
            "contract_number": "7-П/2025", "contract_date": "2025-06-12",
            "customer": _party("ТОО", "Север Девелопмент"),
            "contractor": _party("ТОО", "Альфа Монтаж Групп"),
            "total_amount": "48750000.00", "currency": "KZT",
            "completion_deadline": _dl("2025-11-30"),
        },
    },
    {
        "id": "h02_ru_requisites_table", "lang": "ru",
        "text": (
            "ДОГОВОР № 112/2025 на выполнение отделочных работ\n"
            "Дата заключения: 03.02.2025\n\n"
            "Стоимость работ по настоящему договору — 7 320 000,50 ₸ с учетом НДС.\n"
            "Срок: 180 рабочих дней с даты перечисления аванса.\n\n"
            "РЕКВИЗИТЫ СТОРОН\n"
            "Исполнитель работ (Подрядчик)\nАО «Ремстрой Алматы»\nБИН 123456789012\n\n"
            "Заказчик\nТОО «Жилой Квартал»\nБИН 210987654321\n"
        ),
        "gold": {
            "contract_number": "112/2025", "contract_date": "2025-02-03",
            "customer": _party("ТОО", "Жилой Квартал"),
            "contractor": _party("АО", "Ремстрой Алматы"),
            "total_amount": "7320000.50", "currency": "KZT",
            "completion_deadline": _dur(180, "working_day"),
        },
    },
    {
        "id": "h03_kk_contractor_first", "lang": "kk",
        "text": (
            "Құрылыс мердігерлік шарты № 12-ҚР/25\n"
            "Астана қаласы, 2025 жылғы 3 қазан\n\n"
            "«Нұр Инжиниринг» ЖШС (бұдан әрі — Мердігер) және «Шығыс Қала» АҚ "
            "(бұдан әрі — Тапсырыс беруші) осы шартты жасасты.\n"
            "Шарттың бағасы 9 800 000 теңгені құрайды.\n"
            "Мердігер жұмыстарды 2026 жылғы 20 маусымға дейін аяқтауға міндетті.\n"
        ),
        "gold": {
            "contract_number": "12-ҚР/25", "contract_date": "2025-10-03",
            "customer": _party("АҚ", "Шығыс Қала"),
            "contractor": _party("ЖШС", "Нұр Инжиниринг"),
            "total_amount": "9800000.00", "currency": "KZT",
            "completion_deadline": _dl("2026-06-20"),
        },
    },
    {
        "id": "h04_kk_reversed_org", "lang": "kk",
        "text": (
            "Шарт № 58/2025\n"
            "Алматы қаласы                                   «07» қаңтар 2026 ж.\n\n"
            "Тапсырыс беруші – «Арай Құрылыс» ЖШС\n"
            "Мердігер – «Тау Жол Сервис» ЖШС\n\n"
            "Жұмыстардың жалпы бағасы: 12 500 000,00 тг.\n"
            "Орындау мерзімі: 45 жұмыс күні.\n"
        ),
        "gold": {
            "contract_number": "58/2025", "contract_date": "2026-01-07",
            "customer": _party("ЖШС", "Арай Құрылыс"),
            "contractor": _party("ЖШС", "Тау Жол Сервис"),
            "total_amount": "12500000.00", "currency": "KZT",
            "completion_deadline": _dur(45, "working_day"),
        },
    },
    {
        "id": "h05_mixed_bilingual", "lang": "mixed",
        "text": (
            "ДОГОВОР / ШАРТ № 0415-М\n"
            "Дата / Күні: 05.09.2025\n\n"
            "Заказчик / Тапсырыс беруші: ТОО «Сары Арқа Құрылыс»\n"
            "Подрядчик / Мердігер: ТОО «Дельта Строй Сервис»\n"
            "Сумма договора / Шарт сомасы: 31 400 000 ₸\n"
            "Срок завершения / Аяқтау мерзімі: 120 календарных дней\n"
        ),
        "gold": {
            "contract_number": "0415-М", "contract_date": "2025-09-05",
            "customer": _party("ТОО", "Сары Арқа Құрылыс"),
            "contractor": _party("ТОО", "Дельта Строй Сервис"),
            "total_amount": "31400000.00", "currency": "KZT",
            "completion_deadline": _dur(120, "calendar_day"),
        },
    },
    {
        "id": "h06_ru_million_words", "lang": "ru",
        "text": (
            "ДОГОВОР ПОДРЯДА № Б-23\n"
            "«21» августа 2025 г., г. Шымкент\n\n"
            "Заказчиком по настоящему договору выступает ТОО «Южный Берег».\n"
            "Подрядчиком является ТОО «Гранит Инвест».\n"
            "Общая цена работ составляет 18,6 млн тенге.\n"
            "Работы должны быть выполнены в течение 6 месяцев.\n"
        ),
        "gold": {
            "contract_number": "Б-23", "contract_date": "2025-08-21",
            "customer": _party("ТОО", "Южный Берег"),
            "contractor": _party("ТОО", "Гранит Инвест"),
            "total_amount": "18600000.00", "currency": "KZT",
            "completion_deadline": _dur(6, "month"),
        },
    },
    {
        "id": "h07_ru_usd_numeric_deadline", "lang": "ru",
        "text": (
            "Договор № US-77/2025\n"
            "Дата договора: 14 апреля 2025 г.\n\n"
            "Заказчик: АО «Каспий Терминал»\n"
            "Подрядчик: ТОО «Баланс Монтаж»\n"
            "Стоимость работ составляет 125 000 долларов США.\n"
            "Окончание работ: до 15.12.2026 г.\n"
        ),
        "gold": {
            "contract_number": "US-77/2025", "contract_date": "2025-04-14",
            "customer": _party("АО", "Каспий Терминал"),
            "contractor": _party("ТОО", "Баланс Монтаж"),
            "total_amount": "125000.00", "currency": "USD",
            "completion_deadline": _dl("2026-12-15"),
        },
    },
    {
        "id": "h08_ru_no_currency_no_deadline", "lang": "ru",
        "text": (
            "ДОГОВОР № 9/2025\n"
            "Дата: 18 марта 2025 года\n\n"
            "Заказчик: ТОО «Меридиан Строй»\n"
            "Подрядчик: ТОО «Орион Сервис»\n"
            "Общая сумма договора: 2 300 000,00\n"
            "Сроки выполнения работ определяются календарным графиком.\n"
        ),
        "gold": {
            "contract_number": "9/2025", "contract_date": "2025-03-18",
            "customer": _party("ТОО", "Меридиан Строй"),
            "contractor": _party("ТОО", "Орион Сервис"),
            "total_amount": "2300000.00", "currency": None,
            "completion_deadline": None,
        },
    },
    {
        "id": "h09_kk_ip_party", "lang": "kk",
        "text": (
            "Шарт № К-304\n"
            "2025 жылғы 28 желтоқсан\n\n"
            "Тапсырыс беруші: ЖК «Сейтжанов»\n"
            "Мердігер: «Береке Монтаж» ЖШС\n"
            "Жалпы құны 5 640 000,00 теңге.\n"
            "Жұмыстарды аяқтау мерзімі: 90 күнтізбелік күн.\n"
        ),
        "gold": {
            "contract_number": "К-304", "contract_date": "2025-12-28",
            "customer": _party("ЖК", "Сейтжанов"),
            "contractor": _party("ЖШС", "Береке Монтаж"),
            "total_amount": "5640000.00", "currency": "KZT",
            "completion_deadline": _dur(90, "calendar_day"),
        },
    },
    {
        "id": "h10_mixed_distractors", "lang": "mixed",
        "text": (
            "ДОГОВОР № 41-ДП от 10.11.2025\n\n"
            "Тапсырыс беруші — ТОО «Жетісу Девелопмент», Подрядчик — ТОО «Арна Строй».\n"
            "1. Стоимость работ: 86 000 000 тенге. Аванс 30% — 25 800 000 тенге.\n"
            "2. Срок выполнения работ — 60 календарных дней. Гарантийный срок — 24 месяца.\n"
            "3. Пеня за просрочку — 0,1% от суммы договора за каждый день.\n"
        ),
        "gold": {
            "contract_number": "41-ДП", "contract_date": "2025-11-10",
            "customer": _party("ТОО", "Жетісу Девелопмент"),
            "contractor": _party("ТОО", "Арна Строй"),
            "total_amount": "86000000.00", "currency": "KZT",
            "completion_deadline": _dur(60, "calendar_day"),
        },
    },
    {
        "id": "h11_ru_next_line_roles", "lang": "ru",
        "text": (
            "ДОГОВОР ПОДРЯДА № 305\n"
            "от «02» декабря 2025 г.\n\n"
            "Заказчик\nТОО «Центр Проект»\n"
            "Подрядчик\nТОО «Прогресс Строй Групп»\n\n"
            "Цена договора 64 250 000 тенге.\n"
            "Завершить работы до 01 октября 2026 года.\n"
        ),
        "gold": {
            "contract_number": "305", "contract_date": "2025-12-02",
            "customer": _party("ТОО", "Центр Проект"),
            "contractor": _party("ТОО", "Прогресс Строй Групп"),
            "total_amount": "64250000.00", "currency": "KZT",
            "completion_deadline": _dl("2026-10-01"),
        },
    },
    {
        "id": "h12_kk_ru_mixed_prose", "lang": "mixed",
        "text": (
            "Шарт / Договор № 77/КҚ-2025\n"
            "2025 жылғы 9 шілде\n\n"
            "Осы шарт «Алтын Құрылыс» ЖШС, бұдан әрі «Мердігер», және "
            "ТОО «Тұран Инвест», в дальнейшем «Заказчик», арасында жасалды.\n"
            "Стоимость работ — 22 900 000 тенге.\n"
            "Мердігер жұмысты 75 жұмыс күні ішінде орындайды.\n"
        ),
        "gold": {
            "contract_number": "77/КҚ-2025", "contract_date": "2025-07-09",
            "customer": _party("ТОО", "Тұран Инвест"),
            "contractor": _party("ЖШС", "Алтын Құрылыс"),
            "total_amount": "22900000.00", "currency": "KZT",
            "completion_deadline": _dur(75, "working_day"),
        },
    },
]  # fmt: skip


def make_pdf(text: str, path: Path) -> None:
    font = next(f for f in FONTS if os.path.exists(f))
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    page = doc.new_page()
    page.insert_font(fontname="F0", fontfile=font)
    rc = page.insert_textbox(
        pymupdf.Rect(50, 60, 545, 780), text, fontname="F0", fontsize=11, lineheight=1.5
    )
    assert rc >= 0, "text does not fit the page"
    doc.save(path)


def redacted(doc: str, strings: list[str]) -> bytes:
    d = pymupdf.open(SYN / f"{doc}.pdf")  # type: ignore[no-untyped-call]
    p = d[0]
    for s in strings:
        for r in p.search_for(s):
            p.add_redact_annot(r)
    p.apply_redactions()
    out: bytes = d.tobytes()
    return out


# ---------------------------------------------------------------- scoring


def matches(field: str, gold: Any, value: Any) -> bool:
    if gold is None:
        return False  # anything filled where the document states nothing is fabricated
    if field in ("customer", "contractor"):
        return (
            isinstance(value, dict)
            and str(value.get("legal_form", "")).upper() == gold["legal_form"]
            and " ".join(str(value.get("name", "")).lower().split()) == gold["name"].lower()
        )
    if field == "completion_deadline":
        if not isinstance(value, dict) or value.get("kind") != gold["kind"]:
            return False
        if gold["kind"] == "date":
            return bool(value.get("date") == gold["date"])
        return value.get("amount") == gold["amount"] and value.get("unit") == gold["unit"]
    if field == "total_amount":
        try:
            return Decimal(str(value)) == Decimal(str(gold))
        except InvalidOperation:
            return False
    return str(value).strip() == str(gold).strip()


def run_unit_group(
    provider: Any,
    doc_id: str,
    pdf_path: Path,
    gold: dict[str, Any],
    ask_all: bool,
    redacted_field: str | None,
) -> list[dict[str, Any]]:
    result = pipeline.run(pdf_path, enable_ocr=False)
    out = adapt(result)
    if ask_all:
        missing = list(TYPES.items())
    else:
        missing = [(f.field_name, f.value_type) for f in out.fields if not f.found]
    if not missing:
        return [{"doc": doc_id, "redacted": redacted_field, "skipped": "rules_found_everything"}]
    t0 = time.perf_counter()
    res = run_llm_stage(missing, _page_texts(result), provider)
    lat = round((time.perf_counter() - t0) * 1000)
    filled = {f.field_name: f for f in res.fields}
    rows = []
    for name, _ in missing:
        row: dict[str, Any] = {
            "doc": doc_id, "redacted": redacted_field, "field": name,
            "gold": gold.get(name), "latency_ms": lat, "error": res.error,
            "asked": [n for n, _ in missing], "prompt_version": res.prompt_version,
            "model_value": getattr(res, "model_values", {}).get(name),
            "normalized": getattr(res, "normalized", {}).get(name),
        }  # fmt: skip
        if name in filled:
            f = filled[name]
            row.update(
                status="filled", value=f.normalized_value, raw=f.raw_value,
                located=f.evidence is not None,
                correct=matches(name, gold.get(name), f.normalized_value),
            )  # fmt: skip
            row["wrong_accepted"] = not row["correct"]
        elif name in res.rejected:
            row.update(status="rejected", reason=res.rejected[name])
        else:
            row.update(status="null", correct_null=gold.get(name) is None)
        rows.append(row)
    return rows


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    units = [r for r in rows if "field" in r]
    filled = [r for r in units if r["status"] == "filled"]
    # latency counted once per call
    calls = {(r["doc"], r["redacted"]): r["latency_ms"] for r in units}
    lats = sorted(calls.values())
    return {
        "units": len(units),
        "filled": len(filled),
        "correct": sum(1 for r in filled if r["correct"]),
        "located": sum(1 for r in filled if r["located"]),
        "unlocated": sum(1 for r in filled if not r["located"]),
        "rejected": dict(Counter(r["reason"] for r in units if r["status"] == "rejected")),
        "null": sum(1 for r in units if r["status"] == "null"),
        "null_correct(gold None)": sum(1 for r in units if r.get("correct_null")),
        "wrong_accepted": sum(1 for r in filled if r["wrong_accepted"]),
        "wrong_accepted_located": sum(1 for r in filled if r["wrong_accepted"] and r["located"]),
        "calls": len(lats),
        "latency_ms_mean": round(sum(lats) / len(lats)) if lats else None,
        "latency_ms_median": lats[len(lats) // 2] if lats else None,
        "latency_ms_max": lats[-1] if lats else None,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=["dev", "heldout", "all"], default="all")
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", help="comma list of doc ids / field names filter (substring)")
    a = ap.parse_args()
    settings = Settings(extraction_llm_timeout_s=300)
    factory = default_provider_factory(settings, ledger=InMemoryLedger())
    tmp = Path(tempfile.mkdtemp(prefix="llmx_eval_"))
    provider, why = factory(tmp / "x.pdf")
    if provider is None:
        sys.exit(f"no provider: {why}")
    result: dict[str, Any] = {}
    if a.set in ("dev", "all"):
        rows: list[dict[str, Any]] = []
        for doc, fmap in RED.items():
            gold = json.loads((SYN / f"{doc}.json").read_text())["expected"]
            for fld, strs in fmap.items():
                p = tmp / f"{doc}-{fld}.pdf"
                p.write_bytes(redacted(doc, strs))
                rows += run_unit_group(provider, doc, p, gold, False, fld)
        result["dev"] = {"rows": rows, "summary": summarize(rows)}
        print("DEV", json.dumps(result["dev"]["summary"], ensure_ascii=False), flush=True)
    if a.set in ("heldout", "all"):
        rows = []
        for h in HELDOUT:
            p = tmp / f"{h['id']}.pdf"
            make_pdf(h["text"], p)
            rows += run_unit_group(provider, h["id"], p, h["gold"], True, None)
        result["heldout"] = {"rows": rows, "summary": summarize(rows)}
        print("HELDOUT", json.dumps(result["heldout"]["summary"], ensure_ascii=False), flush=True)
    Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
