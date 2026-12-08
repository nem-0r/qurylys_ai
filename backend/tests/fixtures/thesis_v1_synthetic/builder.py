"""SYNTHETIC thesis_v1-conformant Path A dataset generator (software tests only).

EVERYTHING HERE IS SYNTHETIC: party names, contract numbers, amounts, BoQ items, the Kazakh
texts, the glossary (incl. its "attestation") and the two "annotators" are invented by this
generator. Nothing is a real document, a real reviewer or a real usage attestation, and no
number produced from it may be cited as a finding. Every condition text starts with the line
``SYNTHETIC_MARKER``.

Built per excerpt (thesis_v1, research.protocol.THESIS_V1):
- RU_STANDARD / KZ_STANDARD: generated from one template per doc type (aligned clauses / rows).
- RU_VARIANT / KZ_VARIANT: glossary substitution of the STANDARD text; every substituted span
  is logged with ``standard_surface`` / ``variant_surface`` and variant offsets.
- MIXED_STANDARD / MIXED_VARIANT: ``research.prep.mixed.build_mixed`` (rule
  ``alternate_from_ru``) over the RU / KZ texts of the same terminology; the MIXED_VARIANT log
  is derived segment by segment and checked against the build_mixed output.
- Numeric tokens are identical in all six texts (one source of numbers per excerpt).
- Gold: two synthetic annotators A and B (identical except for planted disagreements that a
  synthetic adjudicator resolves) with supporting spans and exact offsets; contracts carry
  exactly the six thesis fields (no ``currency`` gold), BoQ exactly one gold line.

``write_dataset`` writes ``manifest.json`` + ``texts/`` and returns the ground truth the test's
scripted mock provider needs (``DocTruth``).
"""

from __future__ import annotations

import hashlib
import itertools
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from qurylys.evaluation.normalize import normalize
from qurylys.research.prep.mixed import (
    Segment,
    build_mixed,
    split_numbered_clauses,
    split_table_rows,
)

SYNTHETIC_MARKER = "[SYNTHETIC TEST DATA - generated, not a real document]"
WHEN = "2026-12-01T00:00:00Z"
MIXED_RULE = "alternate_from_ru"
CONDITIONS = (
    "RU_STANDARD",
    "RU_VARIANT",
    "KZ_STANDARD",
    "KZ_VARIANT",
    "MIXED_STANDARD",
    "MIXED_VARIANT",
)
METHODS = {
    "RU_STANDARD": "original",
    "RU_VARIANT": "glossary_substitution",
    "KZ_STANDARD": "bilingual_original",  # synthetic: both languages written by this generator
    "KZ_VARIANT": "glossary_substitution",
    "MIXED_STANDARD": "mixed_rule",
    "MIXED_VARIANT": "mixed_rule",
}
ANNOTATOR_A = "synthetic-annotator-A"
ANNOTATOR_B = "synthetic-annotator-B"
ADJUDICATOR = "synthetic-adjudicator"
GUIDELINE = "synthetic-thesis-v1"
THESIS_CONTRACT_FIELDS = (
    "contract_number",
    "contract_date",
    "customer",
    "contractor",
    "total_amount",
    "completion_deadline",
)
BOQ_INVARIANT_FIELDS = ("item_code", "unit", "quantity", "unit_price", "line_total")
ATTESTATION = (
    "SYNTHETIC attestation: invented usage example for software tests only; not a real source"
)


@dataclass(frozen=True)
class Term:
    concept_key: str
    language: str  # ru | kk
    standard: str
    variant: str
    category: str
    field_scope: tuple[str, ...] = ()


# --- synthetic glossary (both datasets get their own copy) ---------------------------------

CONTRACT_TERMS: dict[str, list[Term]] = {
    "ru": [
        Term("contract_title", "ru", "Договор", "Контракт", "document_label"),
        Term("contractor_role", "ru", "Подрядчик", "Генподрядчик", "role_label", ("contractor",)),
        Term(
            "customer_role", "ru", "Заказчик", "Технический заказчик", "role_label", ("customer",)
        ),
        Term(
            "deadline_label",
            "ru",
            "Срок выполнения работ",
            "Срок производства работ",
            "field_label",
            ("completion_deadline",),
        ),
    ],
    "kk": [
        Term("contract_title", "kk", "шарт", "келісімшарт", "document_label"),
        Term("contractor_role", "kk", "Мердігер", "Бас мердігер", "role_label", ("contractor",)),
        Term(
            "customer_role",
            "kk",
            "Тапсырыс беруші",
            "Техникалық тапсырыс беруші",
            "role_label",
            ("customer",),
        ),
        Term(
            "deadline_label",
            "kk",
            "Жұмыстарды орындау мерзімі",
            "Жұмыстарды жүргізу мерзімі",
            "field_label",
            ("completion_deadline",),
        ),
    ],
}
BOQ_TITLE = {
    "ru": Term("boq_title", "ru", "Ведомость объемов работ", "Дефектная ведомость", "boq_header"),
    "kk": Term("boq_title", "kk", "Жұмыс көлемдерінің ведомосі", "Ақаулар ведомосі", "boq_header"),
}


@dataclass(frozen=True)
class WorkType:
    unit_ru: str
    unit_kk: str
    desc_ru: str
    desc_kk: str
    work_ru: Term
    work_kk: Term
    unit_term_ru: Term | None
    unit_term_kk: Term | None


def _w(key: str, lang: str, std: str, var: str) -> Term:
    return Term(key, lang, std, var, "field_label", ("description",))


def _u(key: str, lang: str, std: str, var: str) -> Term:
    return Term(key, lang, std, var, "unit", ("unit",))


WORK_TYPES: tuple[WorkType, ...] = (
    WorkType(
        "м3",
        "м3",
        "Устройство бетонной подготовки",
        "Бетон дайындамасын орнату",
        _w("work_concrete_prep", "ru", "бетонной подготовки", "подбетонки"),
        _w("work_concrete_prep", "kk", "Бетон дайындамасын", "Бетон төсемін"),
        _u("unit_m3", "ru", "м3", "куб. м"),
        _u("unit_m3", "kk", "м3", "текше метр"),
    ),
    WorkType(
        "м2",
        "м2",
        "Штукатурка стен цементным раствором",
        "Қабырғаларды цемент ерітіндісімен сылау",
        _w("work_plaster", "ru", "Штукатурка", "Оштукатуривание"),
        _w("work_plaster", "kk", "сылау", "сылақтау"),
        _u("unit_m2", "ru", "м2", "кв. м"),
        _u("unit_m2", "kk", "м2", "шаршы метр"),
    ),
    WorkType(
        "т",
        "т",
        "Монтаж арматурных каркасов",
        "Арматура қаңқаларын монтаждау",
        _w("work_rebar", "ru", "Монтаж", "Установка"),
        _w("work_rebar", "kk", "монтаждау", "орнату"),
        _u("unit_t", "ru", "т", "тонна"),
        _u("unit_t", "kk", "т", "тонна"),
    ),
    WorkType(
        "м",
        "м",
        "Прокладка трубопровода из полиэтиленовых труб",
        "Полиэтилен құбырларынан құбыржол төсеу",
        _w("work_pipe", "ru", "Прокладка", "Укладка"),
        _w("work_pipe", "kk", "төсеу", "салу"),
        _u("unit_m", "ru", "м", "п. м"),
        _u("unit_m", "kk", "м", "қума метр"),
    ),
    WorkType(
        "шт",
        "шт",
        "Установка дверных блоков",
        "Есік блоктарын орнату",
        _w("work_doors", "ru", "дверных блоков", "дверных коробок"),
        _w("work_doors", "kk", "Есік блоктарын", "Есік қораптарын"),
        None,  # RU keeps "шт" (no glossary variant in this synthetic glossary)
        _u("unit_pcs", "kk", "шт", "дана"),
    ),
)


def glossary_terms() -> list[Term]:
    terms = [*CONTRACT_TERMS["ru"], *CONTRACT_TERMS["kk"], BOQ_TITLE["ru"], BOQ_TITLE["kk"]]
    for wt in WORK_TYPES:
        terms += [wt.work_ru, wt.work_kk]
        terms += [t for t in (wt.unit_term_ru, wt.unit_term_kk) if t is not None]
    seen: dict[tuple[str, str], Term] = {}
    for t in terms:
        key = (t.concept_key, t.language)
        assert seen.get(key, t) == t, key
        seen[key] = t
    return sorted(seen.values(), key=lambda t: (t.concept_key, t.language))


# --- text construction -----------------------------------------------------------------


NAME_A = ("Алтын", "Көктем", "Шаңырақ", "Тұран", "Береке", "Самал", "Арман", "Жұлдыз")
NAME_B_CUSTOMER = ("Инвест", "Девелопмент", "Капитал")
NAME_B_CONTRACTOR = ("Құрылыс", "Строй Сервис", "Монтаж Групп")


def _name(i: int, second: tuple[str, ...]) -> str:
    return f"{NAME_A[i % len(NAME_A)]} {second[i // len(NAME_A)]}"


def money(d: Decimal) -> str:
    """Printed amount: thousands with a space, decimal comma, two decimals (1 234 567,00)."""
    q = d.quantize(Decimal("0.01"))
    integer, frac = f"{q:.2f}".split(".")
    groups = []
    while len(integer) > 3:
        groups.insert(0, integer[-3:])
        integer = integer[:-3]
    groups.insert(0, integer)
    return " ".join(groups) + "," + frac


def plain(d: Decimal) -> str:
    """Model-style amount: plain decimal with '.' (what the output schema asks for)."""
    return f"{d.quantize(Decimal('0.01')):.2f}"


@dataclass
class DocTruth:
    """Ground truth of one SYNTHETIC excerpt (used by the scripted mock and by the test)."""

    ref: str
    doc_type: str
    index: int
    texts: dict[str, str] = field(default_factory=dict)
    # contract
    number: str = ""
    date_iso: str = ""
    date_text: str = ""
    customer_ru: str = ""
    contractor_ru: str = ""
    customer_kk: str = ""
    contractor_kk: str = ""
    amount: Decimal = Decimal(0)
    deadline_ru: str = ""
    # boq: per condition the printed row cells (code, description, unit, qty, price, total)
    row_cells: dict[str, list[str]] = field(default_factory=dict)
    code: str = ""
    qty: Decimal = Decimal(0)
    price: Decimal = Decimal(0)


def _contract_texts(i: int, num_offset: int) -> tuple[DocTruth, str, str]:
    n = i + num_offset
    number = f"СМР-{n + 1:02d}/25"
    day, month = (i % 27) + 1, (i % 12) + 1
    date_text = f"{day:02d}.{month:02d}.2025"
    customer, contractor = _name(n, NAME_B_CUSTOMER), _name(n, NAME_B_CONTRACTOR)
    amount = Decimal(2_500_000 + 1_234_567 * (n + 1))
    days = 60 + 15 * (n % 9)
    ru = "\n".join(
        [
            SYNTHETIC_MARKER,
            f"Договор подряда № {number}",
            f"г. Астана, {date_text}",
            f"1. Стороны: Заказчик АО «{customer}», Подрядчик ТОО «{contractor}».",
            "2. Подрядчик обязуется выполнить строительно-монтажные работы, "
            "Заказчик обязуется принять и оплатить их.",
            f"3. Общая стоимость работ составляет {money(amount)} тенге, в том числе аванс 30 %.",
            f"4. Срок выполнения работ: {days} календарных дней.",
        ]
    )
    kk = "\n".join(
        [
            SYNTHETIC_MARKER,
            f"Мердігерлік шарт № {number}",
            f"Астана қ., {date_text}",
            f"1. Тараптар: Тапсырыс беруші «{customer}» АҚ, Мердігер «{contractor}» ЖШС.",
            "2. Мердігер құрылыс-монтаж жұмыстарын орындауға, Тапсырыс беруші оларды "
            "қабылдауға және төлеуге міндеттенеді.",
            f"3. Жұмыстардың жалпы құны {money(amount)} теңге, оның ішінде аванс 30 %.",
            f"4. Жұмыстарды орындау мерзімі: {days} күнтізбелік күн.",
        ]
    )
    truth = DocTruth(
        ref="",
        doc_type="contract",
        index=i,
        number=number,
        date_iso=f"2025-{month:02d}-{day:02d}",
        date_text=date_text,
        customer_ru=f"АО «{customer}»",
        contractor_ru=f"ТОО «{contractor}»",
        customer_kk=f"«{customer}» АҚ",
        contractor_kk=f"«{contractor}» ЖШС",
        amount=amount,
        deadline_ru=f"{days} календарных дней",
    )
    return truth, ru, kk


OBJECTS = ("Нурлы", "Самға", "Достык", "Шұғыла", "Арай", "Керуен", "Мирас")


def _boq_texts(i: int, num_offset: int) -> tuple[DocTruth, str, str, WorkType]:
    n = i + num_offset
    wt = WORK_TYPES[n % len(WORK_TYPES)]
    code = f"{(n % len(WORK_TYPES)) + 1:02d}-{(n % 7) + 1:02d}-{100 + n:03d}"
    qty = Decimal(10 + n) + Decimal("0.5")
    price = Decimal(1000 * (20 + 3 * n))
    total = qty * price
    obj = OBJECTS[n % len(OBJECTS)]

    def row(desc: str, unit: str) -> str:
        return f"1 | {code} | {desc} | {unit} | {_qty(qty)} | {money(price)} | {money(total)}"

    ru = "\n".join(
        [
            SYNTHETIC_MARKER,
            "Ведомость объемов работ",
            f"Объект: жилой комплекс «{obj}»",
            "№ | Шифр | Наименование работ | Ед. изм. | Кол-во | Цена, тенге | Сумма, тенге",
            row(wt.desc_ru, wt.unit_ru),
            f"Итого по ведомости: {money(total)} тенге",
        ]
    )
    kk = "\n".join(
        [
            SYNTHETIC_MARKER,
            "Жұмыс көлемдерінің ведомосі",
            f"Нысан: «{obj}» тұрғын үй кешені",
            "№ | Шифр | Жұмыстардың атауы | Өлш. бірл. | Саны | Бағасы, теңге | Сомасы, теңге",
            row(wt.desc_kk, wt.unit_kk),
            f"Ведомость бойынша барлығы: {money(total)} теңге",
        ]
    )
    truth = DocTruth(ref="", doc_type="boq", index=i, code=code, qty=qty, price=price)
    return truth, ru, kk, wt


def _qty(q: Decimal) -> str:
    return f"{q:.1f}".replace(".", ",")


# --- substitution with a strict log ----------------------------------------------------


def _subst_segment(text: str, terms: list[Term], offset: int) -> tuple[str, list[dict[str, Any]]]:
    found: list[tuple[int, int, Term]] = []
    for t in terms:
        for m in re.finditer(rf"(?<!\w){re.escape(t.standard)}(?!\w)", text):
            found.append((m.start(), m.end(), t))
    found.sort(key=lambda x: (x[0], x[1]))
    for (_, a_end, _), (b_start, _, _) in itertools.pairwise(found):
        assert b_start >= a_end, "overlapping glossary matches"
    out: list[str] = []
    log: list[dict[str, Any]] = []
    pos = 0
    for start, end, t in found:
        out.append(text[pos:start])
        v_start = offset + len("".join(out))
        log.append(
            {
                "variant_start": v_start,
                "variant_end": v_start + len(t.variant),
                "variant_surface": t.variant,
                "standard_surface": t.standard,
                "concept_key": t.concept_key,
                "language": t.language,
            }
        )
        out.append(t.variant)
        pos = end
    out.append(text[pos:])
    return "".join(out), log


def substitute(text: str, terms: list[Term]) -> tuple[str, list[dict[str, Any]]]:
    """VARIANT text + strict substitution log (variant offsets, both surfaces)."""
    return _subst_segment(text, terms, 0)


def substitute_mixed(
    std_segments: list[Segment], langs: dict[str, str], terms: dict[str, list[Term]]
) -> tuple[str, list[dict[str, Any]]]:
    """MIXED_VARIANT text + log: each MIXED_STANDARD segment substituted with the glossary
    terms of its own language (segments joined with '\\n' exactly like build_mixed)."""
    parts: list[str] = []
    log: list[dict[str, Any]] = []
    offset = 0
    for i, seg in enumerate(std_segments):
        if i:
            offset += 1  # the joining newline
        new, entries = _subst_segment(seg.text, terms[langs[str(i)]], offset)
        parts.append(new)
        log += entries
        offset += len(new)
    return "\n".join(parts), log


# --- gold labels -----------------------------------------------------------------------


def _span(text: str, span: str, after: int = 0) -> dict[str, Any]:
    start = text.index(span, after)
    return {"supporting_span": span, "span_char_start": start, "span_char_end": start + len(span)}


def _labels_for(
    field: str,
    raw: str,
    span: dict[str, Any],
    *,
    line_key: str = "",
    condition: str | None = None,
    b_raw: str | None = None,
) -> list[dict[str, Any]]:
    """A and B labels (+ adjudicator when B disagrees: b_raw given)."""
    out: list[dict[str, Any]] = []
    for role, who, value in (("A", ANNOTATOR_A, raw), ("B", ANNOTATOR_B, b_raw or raw)):
        label: dict[str, Any] = {
            "field_name": field,
            "line_key": line_key,
            "annotator": who,
            "role": role,
            "raw_value": value,
            "canonical_value": normalize(field, value),
            "flag": "value",
            "guideline_version": GUIDELINE,
            **span,
        }
        if condition is not None:
            label["condition"] = condition
        out.append(label)
    if b_raw is not None:
        out.append(
            {
                "field_name": field,
                "line_key": line_key,
                "annotator": ADJUDICATOR,
                "role": "adjudicator",
                "raw_value": raw,
                "canonical_value": normalize(field, raw),
                "flag": "value",
                "rationale": "SYNTHETIC adjudication: annotator A's reading matches the span",
                "guideline_version": GUIDELINE,
                **span,
            }
        )
    return out


def row_line(text: str) -> tuple[int, str]:
    """(offset, line) of the single BoQ item row ('1 | ...') of a condition text."""
    m = re.search(r"^1 \| .*$", text, flags=re.MULTILINE)
    assert m is not None, text
    return m.start(), m.group(0)


def _cell_span(text: str, k: int) -> dict[str, Any]:
    start, line = row_line(text)
    cells = line.split(" | ")
    head = start + sum(len(c) + 3 for c in cells[:k])
    return _span(text, cells[k], head)


# --- dataset -----------------------------------------------------------------------------


def _variants(
    doc_type: str, ru: str, kk: str, ru_terms: list[Term], kk_terms: list[Term]
) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    split = split_numbered_clauses if doc_type == "contract" else split_table_rows
    ru_v, ru_log = substitute(ru, ru_terms)
    kk_v, kk_log = substitute(kk, kk_terms)
    mixed_s = build_mixed(split(ru), split(kk), MIXED_RULE)
    mixed_v = build_mixed(split(ru_v), split(kk_v), MIXED_RULE)
    assert not mixed_s.warnings and not mixed_v.warnings, (mixed_s.warnings, mixed_v.warnings)
    assert mixed_s.segment_language_map == mixed_v.segment_language_map
    derived, mixed_log = substitute_mixed(
        _mixed_segments(split(ru), split(kk), mixed_s.segment_language_map),
        mixed_s.segment_language_map,
        {"ru": ru_terms, "kk": kk_terms},
    )
    assert derived == mixed_v.text, "MIXED_VARIANT log does not rebuild the build_mixed output"
    texts = {
        "RU_STANDARD": ru,
        "RU_VARIANT": ru_v,
        "KZ_STANDARD": kk,
        "KZ_VARIANT": kk_v,
        "MIXED_STANDARD": mixed_s.text,
        "MIXED_VARIANT": mixed_v.text,
    }
    extra: dict[str, dict[str, Any]] = {c: {} for c in CONDITIONS}
    for cond, log in (("RU_VARIANT", ru_log), ("KZ_VARIANT", kk_log), ("MIXED_VARIANT", mixed_log)):
        assert log, f"{cond}: no glossary substitution"
        extra[cond] = {"substitution_log": log, "substitution_count": len(log)}
    for cond in ("MIXED_STANDARD", "MIXED_VARIANT"):
        extra[cond]["segment_language_map"] = dict(mixed_s.segment_language_map)
    return texts, extra


def _mixed_segments(ru: list[Segment], kk: list[Segment], langs: dict[str, str]) -> list[Segment]:
    return [a if langs[str(i)] == "ru" else b for i, (a, b) in enumerate(zip(ru, kk, strict=True))]


def write_dataset(
    out: Path,
    *,
    name: str,
    kind: str,
    n_contract: int,
    n_boq: int,
    prefix: str,
    num_offset: int,
    disagree: bool,
) -> dict[str, DocTruth]:
    """Write a SYNTHETIC dataset directory; returns {source_doc_ref: DocTruth}."""
    (out / "texts").mkdir(parents=True, exist_ok=True)
    samples: list[dict[str, Any]] = []
    truths: dict[str, DocTruth] = {}
    specs = [("contract", i) for i in range(n_contract)] + [("boq", i) for i in range(n_boq)]
    for rank, (doc_type, i) in enumerate(specs):
        ref = f"{prefix}-{doc_type[:1].upper()}{i:02d}"
        labels: list[dict[str, Any]] = []
        gold_lines: list[dict[str, Any]] = []
        if doc_type == "contract":
            truth, ru, kk = _contract_texts(i, num_offset)
            texts, extra = _variants(doc_type, ru, kk, CONTRACT_TERMS["ru"], CONTRACT_TERMS["kk"])
            raws = {
                "contract_number": truth.number,
                "contract_date": truth.date_text,
                "customer": truth.customer_ru,
                "contractor": truth.contractor_ru,
                "total_amount": money(truth.amount),
                "completion_deadline": truth.deadline_ru,
            }
            for f in THESIS_CONTRACT_FIELDS:
                # planted disagreement: B drops the legal form of customer on excerpt 3,
                # an adjudicator resolves it (agreement 14/15 = 0.933 >= 0.90)
                b_raw = (
                    truth.customer_ru.split(" ", 1)[1].strip("«»")
                    if disagree and i == 3 and f == "customer"
                    else None
                )
                labels += _labels_for(f, raws[f], _span(ru, raws[f]), b_raw=b_raw)
        else:
            truth, ru, kk, wt = _boq_texts(i, num_offset)
            ru_terms = [
                BOQ_TITLE["ru"],
                wt.work_ru,
                *([wt.unit_term_ru] if wt.unit_term_ru else []),
            ]
            kk_terms = [
                BOQ_TITLE["kk"],
                wt.work_kk,
                *([wt.unit_term_kk] if wt.unit_term_kk else []),
            ]
            texts, extra = _variants(doc_type, ru, kk, ru_terms, kk_terms)
            truth.row_cells = {c: row_line(t)[1].split(" | ") for c, t in texts.items()}
            lk = "L01"
            canon_code = normalize("item_code", truth.code)
            assert canon_code is not None
            gold_lines.append({"line_key": lk, "row_order": 1, "item_code_canonical": canon_code})
            cells = truth.row_cells["RU_STANDARD"]
            for f, k in (("item_code", 1), ("unit", 3), ("quantity", 4), ("unit_price", 5)):
                # planted disagreement: B misreads the quantity of excerpt 4 (adjudicated)
                b_raw = "1" + cells[k] if disagree and i == 4 and f == "quantity" else None
                labels += _labels_for(f, cells[k], _cell_span(ru, k), line_key=lk, b_raw=b_raw)
            labels += _labels_for("line_total", cells[6], _cell_span(ru, 6), line_key=lk)
            for cond in CONDITIONS:  # description gold is condition-specific (own text)
                desc = truth.row_cells[cond][2]
                labels += _labels_for(
                    "description", desc, _cell_span(texts[cond], 2), line_key=lk, condition=cond
                )
        truth.ref = ref
        truth.texts = texts
        truths[ref] = truth
        variants: dict[str, Any] = {}
        for cond in CONDITIONS:
            rel = f"texts/{ref}.{cond}.txt"
            (out / rel).write_text(texts[cond], encoding="utf-8")
            variants[cond] = {
                "file": rel,
                "sha256": hashlib.sha256(texts[cond].encode("utf-8")).hexdigest(),
                "construction_method": METHODS[cond],
                "invariants_passed": True,
                "verified_by": "synthetic-generator",
                "verified_at": WHEN,
                **extra[cond],
            }
        samples.append(
            {
                "source_doc_ref": ref,
                "source_doc_group": f"{prefix}-GRP-{doc_type}-{i:02d}",
                # coverage (RD 4.1): 3 projects (5 excerpts each) and 2 templates per doc type
                "source_project": f"{prefix}-PRJ-{i // 5}",
                "template_id": f"{prefix}-TPL-{doc_type}-{i % 2}",
                "doc_type": doc_type,
                "origin": "synthetic",
                "license_note": "SYNTHETIC test data generated by thesis_v1_synthetic/builder.py; "
                "CC0; no real document",
                "source_file_sha256": hashlib.sha256(f"synthetic:{ref}".encode()).hexdigest(),
                "anonymization_status": "not_needed",
                "text_verified_by": "synthetic-generator",
                "text_verified_at": WHEN,
                "selection_rank": rank,
                "variants": variants,
                "gold_lines": gold_lines,
                "gold_labels": labels,
            }
        )
    manifest = {
        "name": name,
        "version": 1,
        "kind": kind,
        "hosted_use_permitted": False,
        "glossary": {
            "name": f"{name}-glossary",
            "version": 1,
            "terms": [
                {
                    "concept_key": t.concept_key,
                    "language": t.language,
                    "standard_form": t.standard,
                    "variant_form": t.variant,
                    "field_scope": list(t.field_scope),
                    "category": t.category,
                    "attestation": ATTESTATION,
                    "valid_a": True,
                    "valid_b": True,
                    "status": "accepted",
                }
                for t in glossary_terms()
            ],
        },
        "samples": samples,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    return truths
