"""BoQ rows -> structured lines (deterministic; no model, no float).

Input: ``ExtractedTable`` objects (cells with text and bbox, columns already mapped to roles by
the header). Output: ``BoqLineRecord`` with, per numeric field, the **raw string** and the
parsed ``Decimal`` side by side, plus the bbox of every source cell.

Row handling
- section rows ("Раздел 1...", "1-бөлім ...") set ``section`` of the following items;
- total rows ("Итого", "НДС 12%", "Всего с НДС", "Жиыны", "ҚҚС-пен барлығы") are kept as
  ``subtotal | total | vat | total_with_vat`` rows so validation can compare against them;
- a line split over two rows is merged and flagged: a description-only row after an item is a
  continuation (``continuation_merged``); a row with code+description and no values followed by
  a row with values only is one item (``values_on_next_row``);
- the column-number row ("1 2 3 4 5 6") and repeated headers are skipped.
"""

# ruff: noqa: RUF001, RUF002, RUF003

from __future__ import annotations

import itertools
import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

from qurylys.core.textnorm import FLAG_FOLDED, FLAG_FUZZY
from qurylys.document_processing.tables.extract import BBox, Cell, ExtractedTable, TableRow
from qurylys.document_processing.tables.numbers import (
    NUMERIC_PRECISION,
    fits_numeric,
    in_numeric_range,
    infer_decimal_mark,
    infer_group_separator,
    parse_number,
    proven_decimal_marks,
    resolve_grouped,
)
from qurylys.document_processing.tables.units import normalize_unit_ex
from qurylys.document_processing.tables.vocab import (
    classify_label_ex,
    header_role,
    header_role_ex,
    is_cost_summary,
    is_header_roles,
    is_section_label_ex,
    is_thousand_unit,
    norm_header,
    total_start_label,
)

ROW_KINDS = ("item", "section", "subtotal", "total", "vat", "total_with_vat")
COST_COMPONENT_FLAG = "cost_component"
# Overheads and profit are added on top of the direct costs and are part of the section total;
# the other components (labour / machines / materials / "of which") break a position's cost
# down, so adding them to the position would count the same money twice.
COST_ADDITIVE_FLAG = "cost_additive"
_COST_ADDITIVE = re.compile(
    r"^(?:накладные\s+расходы|сметная\s+прибыль|плановые\s+накопления"
    r"|үстеме\s+шығыс|сметалық\s+пайда|жоспарлы\s+жинақтар)",
    re.IGNORECASE,
)
# Cost-structure rows of local estimates (RU / KK): overheads, profit, labour / machines /
# materials breakdown, "of which" lines. They carry a price and a total but no unit and no
# quantity, so they are not work items. Bounded vocabulary, anchored at the start of the
# description; bare "материалы" / "машины" only count as a whole label (or before a comma).
_COST_COMPONENT = re.compile(
    r"""^(?:
        в\s*т\s*о\s*м\s+ч\s*и\s*с\s*л\s*е | в\s*т\s*\.\s*ч\b | из\s+них\b
      | оның\s+ішінде | соның\s+ішінде | оның\s+ішінен
      | (?:итого|всего|жиыны|барлығы)?\s*(?:прямые|тікелей)\s+(?:затраты|шығыс)
      | (?:всего|барлығы)\s+по\s+позиции | позиция\s+бойынша\s+барлығы
      | (?:всего|итого)\s+(?:с|вместе\s+с)\s+накладными
      | накладные\s+расходы | үстеме\s+шығыс
      | сметная\s+прибыль | сметалық\s+пайда
      | плановые\s+накопления | жоспарлы\s+жинақтар
      | сметная\s+заработная\s+плата | сметалық\s+жалақы
      | фот\b | фонд\s+оплаты\s+труда
      | (?:оплата|заработная\s+плата|зарплата)\b | еңбекақы | жалақы\b
      | затраты\s+(?:на\s+)?(?:оплату\s+)?труд | затраты\s+труда
      | жұмысшылар\w*\s+еңбег | еңбек\s+шығыны | еңбекке\s+жұмсалған
      | нормативная\s+трудоемкость | нормативтік\s+еңбек\s*сыйымдылығы
      | эксплуатация\s+машин | машины\s+и\s+механизмы | машиналар\s+мен\s+механизмдер
      | машиналарды\s+пайдалану
      | материалы\s*(?:[,;:(]|$) | материалы\s+и\s+изделия | материалдар\s*(?:[,;:(]|$)
      | материалы,?\s+изделия | материалдар,?\s+бұйымдар
      | (?:ндс|ққс)\b
    )""",
    re.IGNORECASE | re.VERBOSE,
)
# "Of which" breakdown rows ("в т.ч. затраты труда машинистов, экипаж 2 чел." in чел.-ч under a
# machine line): they split the parent's cost even when they carry their own unit and quantity,
# so they are cost components whatever their columns hold. A text layer may split the
# abbreviation ("в т .ч."). Bounded, anchored vocabulary only.
_OF_WHICH = re.compile(
    r"^(?:в\s*т\s*о\s*м\s+ч\s*и\s*с\s*л\s*е|в\s*т\s*\.\s*ч\b|из\s+них\b"
    r"|оның\s+ішінде|соның\s+ішінде|оның\s+ішінен)",
    re.IGNORECASE,
)


# Wrapped tail of an "of which" row itself ("экипаж 2 чел.", "чел."): stays with that row.
_OF_WHICH_TAIL = re.compile(r"^(?:экипаж\b|чел\b|человек|адам\b|\d+(?:[.,]\d+)?\s*чел\b)",
                            re.IGNORECASE)  # fmt: skip


def is_of_which(description: str | None) -> bool:
    text = _LEADING_PUNCT.sub("", " ".join((description or "").split()))
    return bool(text) and _OF_WHICH.match(text) is not None


# On a row whose unit cell holds the currency ("Тенге" printed as the unit of a money line) these
# category labels are cost lines too; without a currency unit they may be real positions.
_MONEY_LINE = re.compile(r"^(?:оборудование|перевозки)\b", re.IGNORECASE)
UNIT_COLUMN_SUSPECT_FLAG = "unit_column_suspect"
THOUSAND_FLAG = "cost_unit:thousand"
_CURRENCY_UNIT = re.compile(r"^(?:в)?(?:тенге|теңге|тг|тнг|руб|рублей|₸|kzt)\.?$", re.IGNORECASE)
_LEADING_PUNCT = re.compile(r"^[\s\-–—•*·:.,;]+")


_GROUPED_INT = re.compile(r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+")
_LEADING_GROUP = re.compile(r"\d{3}(?:[ \u00a0\u202f]|[.,]\d|$)")
BLEED_FLAG = "column_bleed_repaired:quantity"
# |quantity * price - total| a repaired split must reach: the total's whole-tenge rounding
_BLEED_MATCH = Decimal(1)


def split_bled_quantity(qty: str, price: str, total: str) -> tuple[str, str] | None:
    """Repair a price whose leading thousands groups were cut into the quantity cell.

    Narrow ruled columns cut "4 | 105 504 379,86" into quantity "4 105" and price
    "504 379,86". The tail groups of the quantity move to the price only when the printed
    numbers do not reconcile with the total and the repaired ones do (to the tenge); any other
    shape returns None. Deterministic: the raw cell texts stay in ``cells``."""
    qty, price = qty.strip(), price.strip()
    if not _GROUPED_INT.fullmatch(qty) or not _LEADING_GROUP.match(price):
        return None
    q0, p0, t = parse_number(qty), parse_number(price), parse_number(total)
    if None in (q0.value, p0.value, t.value) or t.ambiguous or p0.ambiguous:
        return None
    assert q0.value is not None and p0.value is not None and t.value is not None
    if abs(q0.value * p0.value - t.value) <= _BLEED_MATCH:
        return None
    groups = re.split(r"[ \u00a0\u202f]", qty)
    for k in range(1, len(groups)):
        q_raw, p_raw = " ".join(groups[:-k]), " ".join([*groups[-k:], price])
        q, p = parse_number(q_raw).value, parse_number(p_raw).value
        if q is not None and p is not None and abs(q * p - t.value) <= _BLEED_MATCH:
            return q_raw, p_raw
    return None


_GROUPED_AMOUNT = re.compile(r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?")
# a total cell holding a cut price tail in front of a grouped total: "251 69 251" is not a valid
# grouping on its own, but "251" + "69 251" is
_SPACED_GROUPS = re.compile(r"\d{1,3}(?:[ \u00a0\u202f]\d{1,3})+(?:[.,]\d{1,2})?")
DASH_FLAG = "dash_placeholder_dropped"
# "--" printed in an empty neighbouring column ("эксплуатация машин" next to "Всего") and cut
# into this cell: "-- 8928". Two or three dashes, never one (that could be a minus sign).
_DASH_TOKEN = re.compile(r"^[-–—]{2,3}$")


def drop_dash_placeholders(text: str) -> str | None:
    """The cell without leading/trailing dash placeholders when it holds them next to a value,
    else None. "-- 8928" -> "8928"; "--" alone (an empty cell) and "-6 833" are left alone."""
    tokens = text.split()
    if len(tokens) < 2:
        return None
    lo, hi = 0, len(tokens)
    while lo < hi and _DASH_TOKEN.match(tokens[lo]):
        lo += 1
    while hi > lo and _DASH_TOKEN.match(tokens[hi - 1]):
        hi -= 1
    if (lo, hi) == (0, len(tokens)) or lo == hi or not any(c.isdigit() for c in tokens[lo]):
        return None
    return " ".join(tokens[lo:hi])


TOTAL_BLEED_FLAG = "column_bleed_repaired:line_total"


def split_bled_total(qty: str, price: str, total: str) -> tuple[str, str] | None:
    """Repair a price whose trailing thousands groups were cut into the total cell.

    The mirror of ``split_bled_quantity``: "4 | 40 | 231 160 924" is quantity 4, price 40 231,
    total 160 924. Leading groups of the total move to the price only when the printed numbers
    do not reconcile and the repaired ones do (to the tenge)."""
    qty, price, total = qty.strip(), price.strip(), total.strip()
    if not _SPACED_GROUPS.fullmatch(total) or not re.fullmatch(
        r"\d{1,3}(?:[ \u00a0\u202f]\d{3})*", price
    ):
        return None
    q, p0, t0 = parse_number(qty).value, parse_number(price).value, parse_number(total).value
    if q is None or p0 is None:
        return None
    if t0 is not None and abs(q * p0 - t0) <= _BLEED_MATCH:
        return None  # already consistent
    groups = re.split(r"[ \u00a0\u202f]", total)
    for k in range(1, len(groups)):
        p_raw, t_raw = " ".join([price, *groups[:k]]), " ".join(groups[k:])
        if not _GROUPED_INT.fullmatch(p_raw) or not (
            _GROUPED_AMOUNT.fullmatch(t_raw) or re.fullmatch(r"\d{1,3}(?:[.,]\d{1,2})?", t_raw)
        ):
            continue  # both repaired cells must be well-formed numbers
        p, t = parse_number(p_raw).value, parse_number(t_raw).value
        if p is not None and t is not None and abs(q * p - t) <= _BLEED_MATCH:
            return p_raw, t_raw
    return None


ARITH_RESOLVED_FLAG = "ambiguity_resolved_by_arithmetic"
# |quantity * price - total| allowed for a reading to reconcile: the printed rounding of the
# total (whole tenge) or 0.5 %; the two readings of "6,912" differ by a factor of 1000.
_RESOLVE_ABS = Decimal(1)
_RESOLVE_REL = Decimal("0.005")


def resolve_by_arithmetic(
    texts: dict[str, str],
    parsed: dict[str, Decimal | None],
    flags: list[str],
    decimal_marks: frozenset[str] = frozenset(),
) -> tuple[str, Decimal] | None:
    """(role, value) for the one ambiguous cell of a line ("6,912": 6.912 or 6912) whose two
    readings are told apart by quantity x price = total: exactly one reading reconciles with the
    two other, unambiguous values. The grouped reading is never taken with a mark the document
    uses as a decimal mark (``decimal_marks``): "50,000" next to "5000,00" stays as printed.
    None when there is nothing to resolve or both or neither reading reconciles."""
    ambiguous = [r for r in _NUMERIC_ROLES if f"ambiguous:{r}" in flags]
    if len(ambiguous) != 1 or any(parsed.get(r) is None for r in _NUMERIC_ROLES):
        return None
    (role,) = ambiguous
    unit_code = normalize_unit_ex(texts.get("unit") or None)[0]
    if unit_code is not None and " " in unit_code:
        return None  # a pricing base ("1000 шт", "100 м2"): total = quantity / base x price
    raw = texts.get(role, "")
    mark = "," if "," in raw else "." if "." in raw else None
    grouped = resolve_grouped(raw, mark) if mark else None
    decimal = parsed[role]
    if grouped is None or decimal is None:
        return None

    def fits(value: Decimal) -> bool:
        vals = {**parsed, role: value}
        q, p, t = vals["quantity"], vals["unit_price"], vals["line_total"]
        assert q is not None and p is not None and t is not None
        return abs(q * p - t) <= max(_RESOLVE_ABS, abs(t) * _RESOLVE_REL)

    dec_ok, grp_ok = fits(decimal), fits(grouped) and mark not in decimal_marks
    if dec_ok == grp_ok:
        return None
    return role, decimal if dec_ok else grouped


def is_currency_unit(unit: str | None) -> bool:
    """The unit cell holds a currency word ("Тенге", "т енге", "в тенге"), not a unit of work."""
    return bool(unit) and _CURRENCY_UNIT.match("".join((unit or "").split())) is not None


def cost_component_flags(description: str | None, *, money_unit: bool = False) -> tuple[str, ...]:
    """Flags for a cost-structure label (see ``_COST_COMPONENT``), empty when it is none. The
    caller checks that the row has no quantity and a unit that is empty or a currency word."""
    text = _LEADING_PUNCT.sub("", " ".join((description or "").split()))
    if not text:
        return ()
    if _COST_COMPONENT.match(text) is None and not (money_unit and _MONEY_LINE.match(text)):
        return ()
    if _COST_ADDITIVE.match(text):
        return (COST_COMPONENT_FLAG, COST_ADDITIVE_FLAG)
    return (COST_COMPONENT_FLAG,)


# Signature, approval and requisites blocks printed under or inside a table ("Составил", "Проверил",
# "Фамилия И.О.", "М.П.", "Утверждаю", "Главный инженер проекта", "Жасаған", "Тексерген"). A row is
# one of them only when the whole row is made of this bounded vocabulary, person names with
# initials and punctuation / signature lines, and holds no digit at all.
def _fragmented(word: str) -> str:
    """Pattern of a caption word that a PDF text layer may split into letter groups
    ("долж ност ь")."""
    return r"\s?".join(word)


_SIGNATURE_TERM = re.compile(
    r"""
      главн\w*\s+инженер\w*(?:\s+проекта)? | жоба\s+бас\s+инженері | бас\s+инженер\w*
    | составил[аи]? | проверил[аи]? | утвердил[аи]? | разработал[аи]? | утверждаю | согласовано
    | руководитель | директор | {должность} | {подпись} | {инициалы} | {фамилия} | и\.\s?о\.
    | м\.\s?п\. | дата | жасаған | тексерген | бекітемін | келісілді | басшы | лауазымы
    | қолы | тегі | аты-жөні
    """.format(
        должность=_fragmented("должность"),
        подпись=_fragmented("подпись"),
        инициалы=_fragmented("инициалы"),
        фамилия=_fragmented("фамилия"),
    ),
    re.VERBOSE | re.IGNORECASE,
)
_PERSON = re.compile(
    r"[А-ЯЁӘҒҚҢӨҰҮІ][а-яёәғқңөұүі\-]+\s+[А-ЯЁӘҒҚҢӨҰҮІ]\.\s?[А-ЯЁӘҒҚҢӨҰҮІ]\.?"
    r"|[А-ЯЁӘҒҚҢӨҰҮІ]\.\s?[А-ЯЁӘҒҚҢӨҰҮІ]\.\s?[А-ЯЁӘҒҚҢӨҰҮІ][а-яёәғқңөұүі\-]+"
)


def is_signature_block(text: str) -> bool:
    """The row text is a signature / approval / requisites line, not an item (see above)."""
    if not text.strip() or re.search(r"\d", text) or _SIGNATURE_TERM.search(text) is None:
        return False
    # terms and person names can overlap ("Утверждаю М.П." looks like a name): either order clears
    terms_first = _PERSON.sub(" ", _SIGNATURE_TERM.sub(" ", text))
    persons_first = _SIGNATURE_TERM.sub(" ", _PERSON.sub(" ", text))
    return any(not re.search(r"[^\W\d_]", rest) for rest in (terms_first, persons_first))


_TOTAL_START = re.compile(
    r"^\s*(?:в\s+том\s+числе|итого|всего|жиыны|барлығы|жалпы|ндс|ққс|без\s+ндс|с\s+ндс)",
    re.IGNORECASE,
)
_COL_NUMBERS = re.compile(r"^\d{1,2}$")
_NUMERIC_ROLES = ("quantity", "unit_price", "line_total")
# Table schemas whose rows become BoQ lines; resource statements, cost summaries and the like
# have a different shape and are never forced into quantity / unit_price / line_total.
LINE_SCHEMAS = ("item", "quantity_statement")
# A quantity cell with more words than this, containing letters and no parseable number, is
# running text (a misaligned description), not a quantity.
QTY_TEXT_MAX_WORDS = 3


TEXT_SPILL_FLAG = "text_in_numeric_columns"


def _fold_words_from_numeric_cells(d: _Draft) -> None:
    """A row without code or number whose numeric cells hold words and no digit at all is text
    spread across the table (a label over merged cells: "Металл для защиты | кабеля на опоре"):
    the words go to the description, in reading order, with a flag; the raw cells are kept. A
    cell of dashes only ("--") is an empty value and is left alone."""
    if d.texts.get("code") or d.texts.get("row_no"):
        return  # a numbered or coded row keeps its cells: its columns may be misread instead
    numeric = [d.texts.get(r, "") for r in _NUMERIC_ROLES]
    if not any(numeric) or any(any(c.isdigit() for c in t) for t in numeric):
        return
    if not any(_LETTERS.search(t) for t in numeric):
        return
    parts = [d.texts.get("description", "")]
    unit = d.texts.get("unit", "")
    if unit and normalize_unit_ex(unit)[0] is None:
        parts.append(unit)
        d.texts["unit"] = ""
    parts += [t for t in numeric if _LETTERS.search(t)]
    for r in _NUMERIC_ROLES:
        if _LETTERS.search(d.texts.get(r, "")):
            d.texts[r] = ""
    d.texts["description"] = " ".join(p for p in parts if p)
    d.flags.append(TEXT_SPILL_FLAG)


def _is_text_quantity(text: str) -> bool:
    return (
        len(text.split()) > QTY_TEXT_MAX_WORDS
        and any(ch.isalpha() for ch in text)
        and parse_number(text).value is None
    )


_LETTERS = re.compile(r"[^\W\d_]{2,}")


_ROW_NUMBER = re.compile(r"^\d{1,5}(?:[.\-]\d{1,3})*\.?$")


# Lines of the justification column (and estimate-software footers) that wrap below an item:
# normative bases ("РСНБ РК 2022", "ЭСН РК 8.04-01-2024"), coefficients ("Кзтр и Кэм=1,12",
# "=0,3"), supplements ("и доп. вып. 28"), breakdown captions ("из них:") and page footers.
# They are never a section and never an item.
_JUSTIFICATION_NOTE = re.compile(
    r"""^\s*(?:
        (?:ЕСЦ\s*)?(?:РСНБ|ЕСЦ|ЭСН|ССЦ|НДЦС|СпрСЦ|ПрСЦ|Прайс|ОП\s*РСР|ГЭСН|ФЕР|ТЕР|ЕНиР|СЦ\s*РК)\b
      | РК(?:\s+20\d\d)?(?:\s|$) | РК\s*\.?\s*\d\.\d\d-\d\d-20\d\d | \d\.\d\d-\d\d-20\d\d\b
      | ТЧ\s*\d | формула\s+объ[её]ма
      | (?:\d+\s*,\s*)?К(?:зтр|эм|мат|клим|об|пер|экс|ст)\b
      | и\s+доп\b | доп\.\s*вып | вып\.\s*\d | изм\.
      | из\s+них\s*:?\s*$ | состав\s+работ | оның\s+ішінде\s*:?\s*$
      | программный\s+комплекс | бағдарламалық\s+кешен | страниц\w*\s*[-–:]?\s*\d+
      | бет\s*[-–:]\s*\d+
    )""",
    re.IGNORECASE | re.VERBOSE,
)
NOTE_FLAG = "justification_note"
# The estimate software's page footer ("Программный комплекс АВС (редакция 2024.11) 14"): its
# numbers are a version and a page number, never values.
_SOFTWARE_FOOTER = re.compile(r"\(?\s*редакция\s+20\d\d(?:\.\d+)?\s*\)?", re.IGNORECASE)
# A section title that carries the section's total ("Раздел 2. Кровля из них: 18 261 187").
_SECTION_WORD = re.compile(r"^\s*(?:раздел|глава|\d+\s*[-–]?\s*бөлім|бөлім|тарау)\b", re.IGNORECASE)
SECTION_TOTAL_FLAG = "section_total"
# "нормативная трудоемкость 5 чел.-ч" under an item: the labour norm of the position, no money.
_LABOUR_NORM = re.compile(
    r"^\s*(?:(?:нормативн|сметн)\w*\s+)?трудо[её]мкост|^\s*еңбек\s+сыйымдылығ",
    re.IGNORECASE,
)
LABOUR_NORM_FLAG = "labour_norm"
# Hierarchical item numbers in the code column: "49" heads "49.1", "49.1.1" (its breakdown).
_TOP_NUMBER = re.compile(r"^\d{1,5}$")
_SUB_NUMBER = re.compile(r"^\d{1,5}(?:\.\d{1,3}){1,3}$")
# Resource-method estimates (NDCS RK 2022): a priced work line is followed by its resources
# coded "<position>.<group>.<n> <resource code>", group 1 labour, 2 machines, 3 materials,
# 4 equipment, e.g. "2.2.1 315-102-0102". They break the work's cost down.
_NDCS_RESOURCE = re.compile(r"^\d{1,4}\.[1-4]\.\d{1,3}\s+\d{3,4}-\d{2,4}(?:-\d{2,4})*$")


# In the code column any "<token>=<number>" is a coefficient ("=0,3", "К=2", "Kоб =2"); in the
# description it may be a size ("D=110 мм") and stays text.
_COEFFICIENT = re.compile(r"^\s*[\w.]{0,10}\s*=\s*\d")


# The wrapped tail of a volume formula ("36*0,18+36*0,1+12*0,08"): arithmetic, no words.
_FORMULA_TAIL = re.compile(r"^[=\d\s,.:/()*+×xх-]*\d[\d\s,.]*[*+×/][=\d\s,.:/()*+×xх-]*$")


def is_justification_note(text: str, *, code_cell: bool = False) -> bool:
    flat = " ".join(text.split())
    if not flat:
        return False
    return bool(
        _JUSTIFICATION_NOTE.match(flat)
        or (_FORMULA_TAIL.match(flat) is not None and len(re.findall(r"[*+]", flat)) >= 2)
        or (code_cell and _COEFFICIENT.match(flat))
    )


def _row_no(d: _Draft) -> str:
    """The printed item number, or "" when the cell holds something else (a note's first word)."""
    text = d.texts["row_no"]
    return text if _ROW_NUMBER.match(text) else ""


def _has_number(d: _Draft) -> bool:
    return any(parse_number(d.texts[r]).value is not None for r in _NUMERIC_ROLES)


def _has_unreadable_number(d: _Draft) -> bool:
    """A numeric cell with digits that does not parse (two values glued together, split groups)."""
    return any(
        re.search(r"\d", d.texts[r]) and parse_number(d.texts[r]).value is None
        for r in _NUMERIC_ROLES
    )


def _is_note_tail(t: dict[str, str]) -> bool:
    """A line without a number, a code with digits or a capitalised heading: the end of a note
    ("... применяется к строкам ниже.") rather than the start of an item."""
    code, description = t["code"], t["description"]
    if code:
        return not any(ch.isdigit() for ch in code)
    return bool(description) and description[:1].islower()


def _is_prose_row(d: _Draft) -> bool:
    """A note paragraph that runs across the table (coefficients, remarks): words in at least two
    of the unit / quantity / price / total cells and no number anywhere."""
    words = sum(
        1
        for r in ("unit", *_NUMERIC_ROLES)
        if _LETTERS.search(d.texts[r]) and parse_number(d.texts[r]).value is None
    )
    return words >= PROSE_ROW_MIN_TEXT_CELLS and not _has_number(d)


PROSE_ROW_MIN_TEXT_CELLS = 2
# A table with at least this many numbered rows numbers its items: a row without a number is
# then a line of the item above, a note or a cost breakdown, never an item of its own.
NUMBERED_TABLE_MIN_ITEMS = 3


@dataclass(frozen=True)
class CellRef:
    text: str
    bbox: BBox | None
    page_no: int


@dataclass(frozen=True)
class BoqLineRecord:
    row_index: int
    row_kind: str
    page_no: int
    table_mode: str
    item_code: str | None
    description: str | None
    unit_raw: str | None
    unit_normalized: str | None
    quantity: Decimal | None
    unit_price: Decimal | None
    line_total: Decimal | None
    quantity_raw: str | None
    unit_price_raw: str | None
    line_total_raw: str | None
    section: str | None
    flags: tuple[str, ...]
    row_bbox: BBox
    cells: dict[str, CellRef]
    method: str = "rule"

    def cells_json(self) -> dict[str, Any]:
        return {
            role: {"text": c.text, "bbox": list(c.bbox) if c.bbox else None, "page_no": c.page_no}
            for role, c in self.cells.items()
        }


def _union(a: BBox | None, b: BBox | None) -> BBox | None:
    if a is None or b is None:
        return a or b
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


@dataclass
class _Draft:
    page_no: int
    mode: str
    texts: dict[str, str]
    cells: dict[str, CellRef]
    bbox: BBox
    flags: list[str] = field(default_factory=list)
    schema_flags: tuple[str, ...] = ()
    code_from_row_no: bool = False

    def absorb(self, other: _Draft, *, join_description: bool) -> None:
        for role, text in other.texts.items():
            if not text:
                continue
            mine = self.texts.get(role, "")
            self.texts[role] = (
                f"{mine} {text}".strip()
                if role == "description" and join_description
                else (mine or text)
            )
        for role, ref in other.cells.items():
            cur = self.cells.get(role)
            self.cells[role] = (
                CellRef(cur.text or ref.text, _union(cur.bbox, ref.bbox), cur.page_no)
                if cur
                else ref
            )
        self.bbox = _union(self.bbox, other.bbox) or self.bbox


def _draft(
    row: TableRow, roles: dict[int, str], mode: str, schema_flags: tuple[str, ...] = ()
) -> _Draft:
    texts: dict[str, str] = {
        r: "" for r in ("row_no", "code", "description", "unit", *_NUMERIC_ROLES)
    }
    cells: dict[str, CellRef] = {}
    for idx, role in roles.items():
        if idx >= len(row.cells):
            # a short (ragged) row: the column exists in the table, its cell is empty; keeping
            # the role lets validation tell a missing value from a table without the column
            cells[role] = CellRef("", None, row.page_no)
            continue
        c = row.cells[idx]
        texts[role] = " ".join(c.text.split())
        cells[role] = CellRef(texts[role], c.bbox, row.page_no)
    from_row_no = False
    if "code" not in roles.values():  # no printed-code column: the row number stands in, flagged
        for idx, role in roles.items():
            if role == "row_no" and idx < len(row.cells):
                texts["code"] = texts["row_no"]
                cells["code"] = cells["row_no"]
                from_row_no = bool(texts["code"])
    return _Draft(row.page_no, mode, texts, cells, row.bbox, [], schema_flags, from_row_no)


def _label(d: _Draft) -> str:
    return " ".join(t for t in (d.texts["code"], d.texts["description"], d.texts["unit"]) if t)


def _has_values(d: _Draft) -> bool:
    return any(d.texts[r] for r in _NUMERIC_ROLES) or bool(d.texts["unit"])


def _is_column_number_row(d: _Draft, row: TableRow) -> bool:
    vals = [c.text.strip() for c in row.cells if c.text.strip()]
    if len(vals) < 3 or not all(_COL_NUMBERS.match(v) for v in vals):
        return False
    nums = [int(v) for v in vals]
    return nums == list(range(nums[0], nums[0] + len(nums))) and nums[0] <= 1


def _is_gapped_column_number_row(row: TableRow) -> bool:
    """A column-number row whose numbers shared cells or skipped a merged column:
    "1 | 3 4 5 6 | 7 | 8 | 9 | 11". At least five small numbers, strictly increasing from 1 or
    0, covering most of their range, and nothing else in the row."""
    tokens = [t for c in row.cells for t in c.text.split()]
    if len(tokens) < 5 or not all(_COL_NUMBERS.match(t) for t in tokens):
        return False
    nums = [int(t) for t in tokens]
    if nums[0] > 1 or any(b <= a for a, b in itertools.pairwise(nums)) or nums[-1] > 40:
        return False
    return len(nums) >= 0.6 * (nums[-1] - nums[0] + 1)


def _is_repeated_header(row: TableRow) -> bool:
    roles = {r for c in row.cells if c.text and (r := header_role(c.text))}
    return is_header_roles(roles)


class _Builder:
    def __init__(self) -> None:
        self.records: list[BoqLineRecord] = []
        self.section: str | None = None
        self.pending: _Draft | None = None
        self.last_item: _Draft | None = None  # draft of the last emitted item (mergeable)
        # Text-only line(s) after an "of which" row: the head of the NEXT item's name (machine
        # name wrapped above its values row), not a continuation of the breakdown row.
        self.head: _Draft | None = None
        self.last_was_item = False
        self.has_row_no = False  # the table numbers its items: wrapped-item rules apply
        self.cur_rn = ""  # number of the item being read
        self.cur_code = ""  # top-level item number printed in the code column ("49")
        self.qty_two_columns = False  # quantity header has "per unit" and "per project" parts
        # Thousands separator the whole document proves (see ``infer_group_separator``): resolves
        # "938,460" in a document that prints "2,750,432" and never a decimal comma.
        self.group_sep: str | None = None
        # marks the document uses as decimal marks: a cell is never read as grouped by them
        self.decimal_marks: frozenset[str] = frozenset()
        # decimal mark the whole document proves (see ``infer_decimal_mark``)
        self.decimal_mark: str | None = None

    # -- emit ----------------------------------------------------------------------------
    def _emit(self, d: _Draft, kind: str) -> None:
        t = d.texts
        flags = list(d.flags)
        for role in _NUMERIC_ROLES:
            cleaned = drop_dash_placeholders(t.get(role, ""))
            if cleaned is not None:
                t = {**t, role: cleaned}
                flags.append(f"{DASH_FLAG}:{role}")
        if kind == "item" and t["quantity"] and t["unit_price"] and t["line_total"]:
            repaired = split_bled_quantity(t["quantity"], t["unit_price"], t["line_total"])
            if repaired is not None:
                t = {**t, "quantity": repaired[0], "unit_price": repaired[1]}
                flags.append(BLEED_FLAG)
            elif (
                bled := split_bled_total(t["quantity"], t["unit_price"], t["line_total"])
            ) is not None:
                t = {**t, "unit_price": bled[0], "line_total": bled[1]}
                flags.append(TOTAL_BLEED_FLAG)
        parsed: dict[str, Decimal | None] = {}
        for role in _NUMERIC_ROLES:
            raw = t.get(role, "")
            p = parse_number(raw)
            value = p.value
            if p.ambiguous and self.group_sep:
                grouped = resolve_grouped(raw, self.group_sep)
                if grouped is not None:
                    value = grouped
                    p = replace(p, value=grouped, ambiguous=False)
                    flags.append(f"group_separator_resolved:{role}")
            if p.ambiguous and self.decimal_mark and self.decimal_mark in raw:
                p = replace(p, ambiguous=False)  # the decimal reading is the value already
                flags.append(f"decimal_mark_resolved:{role}")
            if p.multi_value:
                flags += [f"unparseable:{role}", "multi_value_cell", f"multi_value_cell:{role}"]
            elif value is not None and not in_numeric_range(value, *NUMERIC_PRECISION[role]):
                # never clamped or rounded: the cell is rejected, the raw text is kept
                value = None
                flags += [
                    f"unparseable:{role}",
                    "numeric_out_of_range",
                    f"numeric_out_of_range:{role}",
                ]
            elif not p.empty and value is None:
                flags.append(f"unparseable:{role}")
            elif value is not None and not fits_numeric(value, *NUMERIC_PRECISION[role]):
                # more fractional digits than the column keeps: the database rounds; the exact
                # digits stay in the *_raw field
                flags.append(f"numeric_scale_rounded:{role}")
            parsed[role] = value
            if p.ambiguous and value is not None:
                flags.append(f"ambiguous:{role}")
        if kind == "item" and not any(f.startswith("cost_unit:") for f in d.schema_flags):
            # (a table priced in thousands has an expected x1000 gap: never resolved by it)
            resolved = resolve_by_arithmetic(t, parsed, flags, self.decimal_marks)
            if resolved is not None:
                role, value = resolved
                parsed[role] = value
                flags = [f for f in flags if f != f"ambiguous:{role}"]
                flags.append(f"{ARITH_RESOLVED_FLAG}:{role}")
        if kind == "item" and not t["code"]:
            flags.append("missing_code")
        if kind == "item" and d.code_from_row_no:
            flags.append("code_is_row_number")
        flags += d.schema_flags
        if kind == "item":
            money_unit = is_currency_unit(t["unit"])
            if money_unit:
                flags.append(UNIT_COLUMN_SUSPECT_FLAG)
            if not t["quantity"] and (money_unit or not t["unit"]):
                flags += cost_component_flags(t["description"], money_unit=money_unit)
            elif is_of_which(t["description"]):
                flags += (COST_COMPONENT_FLAG, "of_which")
            if (
                not t["unit_price"]
                and not t["line_total"]
                and _LABOUR_NORM.match(" ".join(t["description"].split()))
            ):
                flags += (LABOUR_NORM_FLAG, "resource_subline")
        unit_raw = t["unit"] or None
        unit_normalized, unit_flag = normalize_unit_ex(unit_raw) if kind == "item" else (None, None)
        if unit_flag:
            flags.append(unit_flag)
        rec = BoqLineRecord(
            row_index=len(self.records),
            row_kind=kind,
            page_no=d.page_no,
            table_mode=d.mode,
            item_code=t["code"] or None if kind == "item" else None,
            description=(t["description"] or None) if kind == "item" else (_label(d) or None),
            unit_raw=unit_raw if kind == "item" else None,
            unit_normalized=unit_normalized if kind == "item" else None,
            quantity=parsed["quantity"],
            unit_price=parsed["unit_price"],
            line_total=parsed["line_total"],
            quantity_raw=t["quantity"] or None,
            unit_price_raw=t["unit_price"] or None,
            line_total_raw=t["line_total"] or None,
            section=self.section if kind in ("item", "subtotal") else None,
            flags=tuple(dict.fromkeys(flags)),
            row_bbox=d.bbox,
            cells=dict(d.cells),
        )
        self.records.append(rec)
        if kind == "item":
            self.last_item = d
        else:
            self.last_item = None

    def _rebuild_last_item(self) -> None:
        """Re-emit the merged item in place of the last record (same row_index)."""
        assert self.last_item is not None
        self.records.pop()
        self._emit(self.last_item, "item")

    def _flush_pending(self) -> None:
        if self.pending is not None:
            d, self.pending = self.pending, None
            self._emit(d, "item")
            self.last_was_item = True

    # -- rows ----------------------------------------------------------------------------
    def row(
        self,
        row: TableRow,
        roles: dict[int, str],
        mode: str,
        schema_flags: tuple[str, ...] = (),
    ) -> None:
        if not any(c.text.strip() for c in row.cells):
            return
        if _is_repeated_header(row):
            return
        if is_signature_block(" ".join(c.text for c in row.cells if c.text.strip())):
            self._flush_pending()  # never an item, a section or a total; a wrapped line of the
            self.last_item = None  # item above must not continue across it
            self.last_was_item = False
            return
        d = _draft(row, roles, mode, schema_flags)
        if _is_column_number_row(d, row) or _is_gapped_column_number_row(row):
            return
        if self._skip_note(d):
            return
        if self.head is not None and self._take_head(d):
            return
        if _NDCS_RESOURCE.match(" ".join(d.texts["code"].split())):
            d.schema_flags = (*d.schema_flags, "resource_subline")
        elif self.has_row_no:
            self._mark_subline(d)
        else:
            self._mark_code_subline(d)
        if self.qty_two_columns:
            self._project_quantity(d)
        if "resource_subline" in d.schema_flags and _has_unreadable_number(d):
            return  # a resource line with glued or broken numbers adds nothing to its item
        if (
            _is_text_quantity(d.texts["quantity"])
            and parse_number(d.texts["unit_price"]).value is None
            and parse_number(d.texts["line_total"]).value is None
        ):
            # prose in the quantity column and no money: not a BoQ row, never an item
            self._flush_pending()
            return
        _fold_words_from_numeric_cells(d)
        no_qty_price = not d.texts["quantity"] and not d.texts["unit_price"]

        if self.has_row_no and not _row_no(d) and self._wrapped_row(d, row):
            return

        if (
            self.has_row_no
            and _row_no(d)
            and not _has_number(d)
            and d.texts["unit"]
            and (d.texts["code"] or d.texts["description"])
        ):
            # head line of a wrapped item: words in the unit cell are overflow of the description
            d.texts["description"] = f"{d.texts['description']} {d.texts['unit']}".strip()
            d.texts["unit"] = ""
            d.cells["unit"] = CellRef("", None, d.page_no)  # the column stays, now empty

        if self.pending is not None:
            if not d.texts["code"] and not d.texts["description"] and _has_values(d):
                self.pending.absorb(d, join_description=False)
                self.pending.flags.append("values_on_next_row")
                p, self.pending = self.pending, None
                self._emit(p, "item")
                self.last_was_item = True
                return
            self._flush_pending()

        label = _label(d)
        total_label, total_flag = total_start_label(label, _TOTAL_START) if label else (None, None)
        if no_qty_price and total_label:
            kind, kind_flag = classify_label_ex(total_label)
            if kind:
                d.flags.extend(f for f in (total_flag, kind_flag) if f)
                self._set_total_value(d)
                self._emit(d, kind)
                self.last_was_item = False
                return
        if (
            no_qty_price
            and d.texts["line_total"]
            and not d.texts["unit"]
            and not d.texts["code"]
            and _SECTION_WORD.match(label)
            and is_section_label_ex(label)[0]
        ):
            # a section title with its total: the section's sum, never an item that adds to it
            d.flags.append(SECTION_TOTAL_FLAG)
            self.section = label
            self._emit(d, "section")
            self.last_was_item = False
            return
        if no_qty_price and not d.texts["line_total"] and not d.texts["unit"]:
            is_section, section_flag = is_section_label_ex(label)
            if is_section or (not d.texts["code"] and not self.last_was_item):
                if section_flag:
                    d.flags.append(section_flag)
                self.section = label
                self._emit(d, "section")
                self.last_was_item = False
                return
            if not d.texts["code"] and d.texts["description"] and self.last_item is not None:
                if is_of_which(self.last_item.texts["description"]) and not _OF_WHICH_TAIL.match(
                    " ".join(d.texts["description"].split())
                ):
                    self.head = d  # first line of the next item's name, see ``_take_head``
                    return
                self.last_item.absorb(d, join_description=True)
                self.last_item.flags.append("continuation_merged")
                self._rebuild_last_item()
                return
            if d.texts["code"] and d.texts["description"]:
                self.pending = d
                return
            if label:
                self.section = label
                self._emit(d, "section")
                self.last_was_item = False
            return
        self._emit(d, "item")
        self.last_was_item = True

    def _skip_note(self, d: _Draft) -> bool:
        """A row without numbers whose code cell (or whole label) is a justification note.

        The note is dropped from the code; a description beside it continues the item above
        through the usual rules. True when nothing else is left in the row (it is consumed
        without touching the item, section or pending state)."""
        t = d.texts
        if _SOFTWARE_FOOTER.search(f"{t['code']} {t['description']}"):
            return True
        if any(t[r].strip() for r in _NUMERIC_ROLES):
            return False
        if is_justification_note(t["code"], code_cell=True):
            t["code"] = ""
            d.flags.append(NOTE_FLAG)
        if not t["code"] and is_justification_note(t["description"]):
            t["description"] = ""
        # the note may start in the number column ("СпрСЦ" | "04.2025", a price basis and its
        # date printed under the code of the item above)
        stray_no = t["row_no"] if not _ROW_NUMBER.match(t["row_no"]) else ""
        if stray_no and not t["unit"]:
            label = " ".join(x for x in (stray_no, t["code"], t["description"]) if x)
            if is_justification_note(label):
                t["row_no"] = t["code"] = t["description"] = ""
                d.flags.append(NOTE_FLAG)
        return not (t["code"] or t["description"] or t["unit"] or t["row_no"])

    def _mark_code_subline(self, d: _Draft) -> None:
        """Tables numbered in the code column: an item "49" with its own values heads the rows
        "49.1", "49.1.1" that break its cost down; they are flagged like resource sublines so
        they never add to sums a second time."""
        code = " ".join(d.texts["code"].split())
        if _TOP_NUMBER.match(code):
            self.cur_code = code if _has_number(d) else ""
        elif self.cur_code and _SUB_NUMBER.match(code) and code.startswith(f"{self.cur_code}."):
            d.schema_flags = (*d.schema_flags, "resource_subline")
        elif code:
            self.cur_code = ""

    def _mark_subline(self, d: _Draft) -> None:
        """Resource lines under an item (numbered 1.1, 1.1.1 under item 1) stay visible but are
        flagged: they break the item's cost down instead of adding to it."""
        rn = _row_no(d)
        if not rn:
            return
        if self.cur_rn and rn.startswith(f"{self.cur_rn}."):
            d.schema_flags = (*d.schema_flags, "resource_subline")
        else:
            self.cur_rn = rn

    def _project_quantity(self, d: _Draft) -> None:
        """A quantity column split into "per unit" and "per project" holds both numbers in one
        cell on resource lines ("2,48 66,46"): the project quantity is the second one."""
        found = _AMOUNT.findall(d.texts["quantity"])
        if len(found) == 2 and len(" ".join(found)) >= len(d.texts["quantity"].strip()) - 2:
            d.texts["quantity"] = found[1]
            d.flags.append("quantity_project_of_two")

    def _wrapped_row(self, d: _Draft, row: TableRow) -> bool:
        """Rows without a row number in a table that numbers its items: lines of an item that
        wraps over several printed lines. True when the row was consumed."""
        t = d.texts
        if not _has_number(d):
            full = " ".join(c.text for c in row.cells if c.text.strip())
            is_section, section_flag = is_section_label_ex(" ".join(full.split()))
            if is_section:
                if section_flag:
                    d.flags.append(section_flag)
                self._flush_pending()
                d.texts["description"] = " ".join(full.split())
                for role in ("code", "unit", *_NUMERIC_ROLES):
                    d.texts[role] = ""
                self.section = d.texts["description"]
                self._emit(d, "section")
                self.last_was_item = False
                return True
            if _is_prose_row(d):
                self._flush_pending()
                return True
            if (
                self.pending is not None
                and _row_no(self.pending)
                and (t["code"] or t["description"])
            ):
                self.pending.absorb(d, join_description=True)
                self.pending.flags.append("multiline_item_merged")
                return True
            if not t["code"] and not t["description"]:
                return True  # page footer, dashes, stray cell: nothing to keep
            if (
                self.pending is None
                and _is_note_tail(t)
                and (t["code"] or not self.last_was_item)  # else: a wrapped line of the item above
            ):
                return True  # last line of a note paragraph across the table
            # "СП - 8%" line under an item (dashes only): not an item itself
            return (
                self.last_was_item
                and not t["code"]
                and not t["unit"]
                and any(t[r] for r in _NUMERIC_ROLES)
            )
        if _TOTAL_START.match(" ".join(c.text for c in row.cells if c.text.strip())):
            return False  # totals keep their own handling
        if (
            self.pending is not None
            and _row_no(self.pending)
            and (t["unit"] or t["quantity"])
            and (t["code"] or t["description"])
        ):
            self.pending.absorb(d, join_description=True)
            self.pending.flags.append("multiline_item_merged")
            p, self.pending = self.pending, None
            self._emit(p, "item")
            self.last_was_item = True
            return True
        if self.last_was_item and not t["code"] and not t["unit"] and not t["quantity"]:
            return True  # overhead / profit breakdown line under an item: not an item itself
        # section cost breakdown (materials, overheads, labour): not items
        return not t["quantity"] and not _TOTAL_START.match(_label(d))

    def _set_total_value(self, d: _Draft) -> None:
        """Totals may sit in any right-hand cell of a merged row: take the rightmost number."""
        if d.texts["line_total"] and parse_number(d.texts["line_total"]).value is not None:
            return
        for role in ("unit_price", "quantity", "unit"):
            if d.texts[role] and parse_number(d.texts[role]).value is not None:
                d.texts["line_total"] = d.texts[role]
                d.cells["line_total"] = d.cells.get(role, d.cells.get("line_total"))  # type: ignore[assignment]
                return

    def _merge_head_into_last(self, head: _Draft) -> None:
        """Fallback: the held head line was not followed by an item, keep the old reading."""
        if self.last_item is None:
            return
        self.last_item.absorb(head, join_description=True)
        self.last_item.flags.append("continuation_merged")
        self._rebuild_last_item()

    def _take_head(self, d: _Draft) -> bool:
        """Resolve a held head line against the next row. True when the row was consumed."""
        head, self.head = self.head, None
        if head is None:
            return False
        t = d.texts
        if not t["code"] and t["description"] and not t["unit"] and not _has_number(d):
            head.absorb(d, join_description=True)  # the name wraps over one more line
            self.head = head
            return True
        if t["code"] and t["description"] and _has_values(d):
            t["description"] = f"{head.texts['description']} {t['description']}".strip()
            ref, own = head.cells.get("description"), d.cells.get("description")
            if ref is not None and own is not None and ref.page_no == own.page_no:
                d.cells["description"] = CellRef(t["description"], _union(ref.bbox, own.bbox),
                                                 own.page_no)  # fmt: skip
            d.bbox = _union(head.bbox, d.bbox) or d.bbox
            d.flags.append("head_line_merged")
            return False
        self._merge_head_into_last(head)
        return False

    def finish(self) -> None:
        if self.head is not None:
            head, self.head = self.head, None
            self._merge_head_into_last(head)
        self._flush_pending()


# --- cost summaries (сводный сметный расчет, объектная смета) --------------------------------

_AMOUNT = re.compile(
    r"(?<![\d.,])(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{1,3}(?:[ \u00a0]\d{3})+(?:[.,]\d+)?"
    r"|\d+(?:[.,]\d+)?)(?!\d)"
)
_TRAILING_AMOUNTS = re.compile(
    r"(?:\s+(?:[-–—]{1,3}|\d{1,3}(?:,\d{3})+\.\d+|\d{1,3}(?:[ \u00a0]\d{3})*[.,]\d+"
    r"|\d+[.,]\d+))+\s*$"
)
_SUMMARY_SECTION = re.compile(
    r"^\s*(?:(?:часть|глава|раздел|этап|бөлім|тарау)\b|\d+[-\s]*(?:бөлім|тарау))", re.IGNORECASE
)
_TOTAL_COLUMN = re.compile(r"(всего|итого|общ)")
_NUMBERING_SCAN_ROWS = 8
_NOT_MONEY = re.compile(r"трудоемк|чел[-.\s]*ч", re.IGNORECASE)
_PAGE_FOOTER = re.compile(r"\s*страниц\w*\s*[-–:]?\s*\d+\s*$", re.IGNORECASE)


def _is_numbering_tokens(tokens: list[str]) -> bool:
    if len(tokens) < 3 or not all(t.isdigit() and len(t) <= 2 for t in tokens):
        return False
    nums = [int(t) for t in tokens]
    return nums[0] <= 2 and nums == list(range(nums[0], nums[0] + len(nums)))


def _summary_total_col(table: ExtractedTable) -> int | None:
    """Column of the total: the last column whose header says всего / итого / общая, else the
    column mapped to ``line_total``."""
    cands = [
        i for i, t in sorted(table.header_texts.items()) if _TOTAL_COLUMN.search(norm_header(t))
    ]
    if cands:
        return cands[-1]
    return next((i for i, r in table.roles.items() if r == "line_total"), None)


class _SummaryBuilder:
    """Rows of a cost summary as ``section`` / ``subtotal`` / ``total`` lines: description and
    the stated total (the last amount of the total column) with evidence; never quantity or unit
    price, never items. Amounts are kept as printed (thousands stay thousands)."""

    def __init__(self, records: list[BoqLineRecord]) -> None:
        self.records = records
        self.section: str | None = None
        self.last: int | None = None  # index in records of the line a wrapped row continues

    def table(self, table: ExtractedTable) -> None:
        total_col = _summary_total_col(table)
        desc_col = next((i for i, r in table.roles.items() if r == "description"), None)
        if desc_col is None:
            return
        texts = list(table.header_texts.values())
        flags: list[str] = [
            "table_schema:summary",
            f"column_confidence:{table.confidence:.2f}",
        ]
        if is_thousand_unit(texts):
            flags.append(THOUSAND_FLAG)
        rows = table.rows
        for n, row in enumerate(rows[:_NUMBERING_SCAN_ROWS]):
            if _is_numbering_tokens(" ".join(c.text for c in row.cells).split()):
                rows = rows[n + 1 :]  # header remnants above the column-number row
                break
        self.last = None
        for row in rows:
            self._row(row, table, desc_col, total_col, tuple(flags))

    def _row(
        self,
        row: TableRow,
        table: ExtractedTable,
        desc_col: int,
        total_col: int | None,
        flags: tuple[str, ...],
    ) -> None:
        cells = row.cells
        if not any(c.text.strip() for c in cells):
            return
        if _is_numbering_tokens(" ".join(c.text for c in cells).split()):
            return
        desc_cell = cells[desc_col] if desc_col < len(cells) else None
        label = _PAGE_FOOTER.sub("", " ".join((desc_cell.text if desc_cell else "").split()))
        if not any(ch.isalpha() for ch in label) or _NOT_MONEY.search(label):
            return  # page number, stamp, labour-hours memo line: not a summary cost row
        total_cell = cells[total_col] if total_col is not None and total_col < len(cells) else None
        amounts = _AMOUNT.findall(total_cell.text) if total_cell else []
        from_description = False
        if not amounts and (m := _TRAILING_AMOUNTS.search(label)):
            amounts = _AMOUNT.findall(m.group(0))
            from_description = True
        if (m := _TRAILING_AMOUNTS.search(label)) is not None:
            label = label[: m.start()].strip()
        value: Decimal | None = None
        raw: str | None = None
        if amounts:
            raw = amounts[-1].strip()
            value = parse_number(raw).value
        if value is None:
            self._without_total(row, table, label, flags, desc_cell)
            return
        row_flags = list(flags)
        if len(amounts) > 1:
            row_flags.append("summary_total_rightmost")
        if from_description:
            row_flags.append("summary_total_from_description")
        if parse_number(raw).ambiguous:
            row_flags.append("ambiguous:line_total")
        if not in_numeric_range(value, *NUMERIC_PRECISION["line_total"]):
            row_flags += ["unparseable:line_total", "numeric_out_of_range:line_total"]
            value = None
        kind, kind_flag = classify_label_ex(label)
        kind = kind or "subtotal"
        if kind_flag:
            row_flags.append(kind_flag)
        refs: dict[str, CellRef] = {}
        if desc_cell is not None:
            refs["description"] = CellRef(label, desc_cell.bbox, row.page_no)
        evidence = total_cell if total_cell is not None and total_cell.text.strip() else desc_cell
        if evidence is not None:
            refs["line_total"] = CellRef(
                " ".join(evidence.text.split()), evidence.bbox, row.page_no
            )
        self._append(
            BoqLineRecord(
                row_index=len(self.records),
                row_kind=kind,
                page_no=row.page_no,
                table_mode=table.mode,
                item_code=None,
                description=label or None,
                unit_raw=None,
                unit_normalized=None,
                quantity=None,
                unit_price=None,
                line_total=value,
                quantity_raw=None,
                unit_price_raw=None,
                line_total_raw=raw,
                section=self.section,
                flags=tuple(dict.fromkeys(row_flags)),
                row_bbox=row.bbox,
                cells=refs,
            )
        )

    def _without_total(
        self,
        row: TableRow,
        table: ExtractedTable,
        label: str,
        flags: tuple[str, ...],
        desc_cell: Cell | None,
    ) -> None:
        if not label:
            return
        if _SUMMARY_SECTION.match(label) and not _TOTAL_START.match(label):
            self.section = label
            self._append(
                BoqLineRecord(
                    row_index=len(self.records),
                    row_kind="section",
                    page_no=row.page_no,
                    table_mode=table.mode,
                    item_code=None,
                    description=label,
                    unit_raw=None,
                    unit_normalized=None,
                    quantity=None,
                    unit_price=None,
                    line_total=None,
                    quantity_raw=None,
                    unit_price_raw=None,
                    line_total_raw=None,
                    section=None,
                    flags=flags,
                    row_bbox=row.bbox,
                    cells={"description": CellRef(label, desc_cell.bbox, row.page_no)}
                    if desc_cell is not None
                    else {},
                )
            )
            return
        if self.last is not None and not label[:1].isupper():  # a wrapped line of the row above
            prev = self.records[self.last]
            merged_flags = tuple(dict.fromkeys((*prev.flags, "continuation_merged")))
            self.records[self.last] = replace(
                prev,
                description=f"{prev.description or ''} {label}".strip(),
                flags=merged_flags,
                row_bbox=_union(prev.row_bbox, row.bbox) or prev.row_bbox,
            )
            if prev.row_kind == "section":
                self.section = self.records[self.last].description

    def _append(self, rec: BoqLineRecord) -> None:
        self.records.append(rec)
        self.last = len(self.records) - 1


def _quantity_split(table: ExtractedTable) -> bool:
    col = next((i for i, r in table.roles.items() if r == "quantity"), None)
    text = norm_header(table.header_texts.get(col, "")) if col is not None else ""
    ru = "проект" in text and bool(re.search(r"на(?:ед|единиц)", text))
    kk = "жоба" in text and "бірлік" in text
    return ru or kk


def _numbers_items(table: ExtractedTable) -> bool:
    col = next((i for i, r in table.roles.items() if r == "row_no"), None)
    if col is None:
        return False
    numbered = sum(
        1
        for row in table.rows
        if col < len(row.cells) and _ROW_NUMBER.match(" ".join(row.cells[col].text.split()))
    )
    return numbered >= NUMBERED_TABLE_MIN_ITEMS


def _header_match_flags(table: ExtractedTable) -> tuple[str, ...]:
    """``match:folded`` / ``match:fuzzy`` when a column role was mapped only by a tolerant reading
    of its header (the exact reading failed); empty for exactly matched headers."""
    flags: set[str] = set()
    for col, role in table.roles.items():
        mapped, flag = header_role_ex(table.header_texts.get(col, ""))
        if flag and mapped == role:
            flags.add(flag)
    if FLAG_FUZZY in flags:
        return (FLAG_FUZZY,)
    return (FLAG_FOLDED,) if flags else ()


def build_boq_lines(tables: Sequence[ExtractedTable]) -> list[BoqLineRecord]:
    """Structured BoQ lines from the extracted tables, in document order."""
    b = _Builder()
    numeric_cells = [
        row.cells[i].text
        for table in tables
        if table.schema in LINE_SCHEMAS
        for row in table.rows
        for i, role in table.roles.items()
        if role in _NUMERIC_ROLES and i < len(row.cells)
    ]
    b.group_sep = infer_group_separator(numeric_cells)
    b.decimal_marks = proven_decimal_marks(numeric_cells)
    b.decimal_mark = infer_decimal_mark(numeric_cells)  # never the same mark as group_sep
    summary = _SummaryBuilder(b.records)
    for table in tables:
        if table.schema == "summary" and is_cost_summary(list(table.header_texts.values())):
            summary.table(table)
            b.last_item = None  # a wrapped item never continues across a summary table
            continue
        if table.schema not in LINE_SCHEMAS:
            continue
        b.last_was_item = False
        b.has_row_no = _numbers_items(table)
        b.qty_two_columns = _quantity_split(table)
        schema_flags: tuple[str, ...] = (
            f"table_schema:{table.schema}",
            f"column_confidence:{table.confidence:.2f}",
            *_header_match_flags(table),
        )
        if table.roles_source == "arithmetic":
            schema_flags += ("roles_from_arithmetic",)
        if table.cost_unit_evidence:  # amounts printed in thousands: validation reads the flag
            schema_flags += (THOUSAND_FLAG, f"cost_unit_evidence:{table.cost_unit_evidence}")
        for row in table.rows:
            b.row(row, table.roles, table.mode, schema_flags)
        b.finish()
    return b.records


BOQ_LINES_SKIPPED_NOTE = "boq_lines_skipped_for_doc_type"
# For an unclassified document a table must have mapped at least this share of its header columns.
UNKNOWN_DOC_MIN_CONFIDENCE = 0.5
_CONF_FLAG = re.compile(r"^column_confidence:(\d+(?:\.\d+)?)$")


def _line_confidence(rec: BoqLineRecord) -> float:
    for f in rec.flags:
        if m := _CONF_FLAG.match(f):
            return float(m.group(1))
    return 0.0


def lines_for_doc_type(
    lines: Sequence[BoqLineRecord], doc_type: str
) -> tuple[tuple[BoqLineRecord, ...], str | None]:
    """Product rule: BoQ lines are persisted for ``boq`` documents; for ``unknown`` only from
    ``item`` tables with column confidence >= UNKNOWN_DOC_MIN_CONFIDENCE; never for
    ``contract`` / ``other`` (annex tables of a contract are not a BoQ). Returns the lines to
    persist and a stage note (not an error) when something was dropped."""
    if doc_type == "boq":
        return tuple(lines), None
    if doc_type == "unknown":
        kept = tuple(
            ln
            for ln in lines
            if "table_schema:item" in ln.flags
            and _line_confidence(ln) >= UNKNOWN_DOC_MIN_CONFIDENCE
        )
    else:
        kept = ()
    if len(kept) == len(lines):
        return kept, None
    return kept, f"{BOQ_LINES_SKIPPED_NOTE}: doc_type={doc_type}, {len(lines) - len(kept)} row(s)"


def reject_out_of_range(rec: BoqLineRecord) -> BoqLineRecord:
    """Last line of defence before a ``boq_line`` insert: any numeric the column cannot store
    (non-finite or too many integer digits for its NUMERIC precision) becomes ``None`` with the
    ``numeric_out_of_range`` flags; the raw text is untouched. Returns ``rec`` itself when every
    value fits."""
    bad = [
        role
        for role in _NUMERIC_ROLES
        if (v := getattr(rec, role)) is not None
        and not in_numeric_range(v, *NUMERIC_PRECISION[role])
    ]
    if not bad:
        return rec
    extra = ["numeric_out_of_range"]
    for role in bad:
        extra += [f"unparseable:{role}", f"numeric_out_of_range:{role}"]
    changes: dict[str, Any] = {role: None for role in bad}
    changes["flags"] = tuple(dict.fromkeys((*rec.flags, *extra)))
    return replace(rec, **changes)


def numeric_range_note(lines: Sequence[BoqLineRecord]) -> str | None:
    """Stage-error text for rejected out-of-range cells (None when there are none)."""
    cells = {role: 0 for role in _NUMERIC_ROLES}
    rows = 0
    for ln in lines:
        hit = False
        for role in _NUMERIC_ROLES:
            if f"numeric_out_of_range:{role}" in ln.flags:
                cells[role] += 1
                hit = True
        rows += hit
    total = sum(cells.values())
    if not total:
        return None
    detail = ", ".join(f"{r}={n}" for r, n in cells.items() if n)
    return (
        f"numeric_out_of_range: {total} cell(s) in {rows} row(s) exceed the stored precision "
        f"({detail}); values rejected, raw text kept, other rows unaffected"
    )
