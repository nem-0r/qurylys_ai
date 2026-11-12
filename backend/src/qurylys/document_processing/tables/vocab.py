"""RU/KZ header and row-label vocabulary for BoQ tables."""

# ruff: noqa: RUF001
from __future__ import annotations

import re
from functools import lru_cache

from qurylys.core.textnorm import (
    Keyword,
    Vocab,
    repair_string,
)

ROLES = ("row_no", "code", "description", "unit", "quantity", "unit_price", "line_total")

_STRIP = re.compile(r"[\s.,;:()/\\\-_–—]+")

_DESCRIPTION = re.compile(r"(наименован|атауы|атау|описан|сипаттам|содержан)")
_COST = re.compile(r"(стоим|стть|стсть|цена|баға|құны|сумма|сомасы)")
_PER_UNIT = re.compile(r"(единиц|заед|наед|бірлік|бірл|бірөлшем)")
_TOTAL_WORD = re.compile(r"(всего|общ|итого|барлығ|жалпы|жиыны)")
_UNIT = re.compile(r"^(едизм|едмер|ед$|единица|едизмер|өлшбір|өлшембір|өлш)")
_UNIT_ANY = re.compile(r"(едизм|единиц[аы]измер|өлшембірл|өлшбір)")
_QUANTITY = re.compile(r"(колво|количеств|колич|^кол$|^кво$|саны|көлем|объем|объём)")
_QUANTITY_FIRST = re.compile(r"^(колво|количеств|саны|көлем)")
_CODE = re.compile(r"(шифр|обоснован|^код|код[аы]?ресурс|кодресурс|^рс|негіздем|нормативн)")
_ROW_NO = re.compile(r"^(№|n$|no$|номер|пп|поз|нөмір|нп|реттік)|^п/?п")
_ROW_NO_ONLY = re.compile(r"^(№|n|no|пп|нп|номер|номерпопорядку|нөмір|поз|позиция|т/?б)+$")
_LABOUR_INTENSITY = re.compile(r"(трудоемк|трудозатрат|еңбексыйымд|еңбекшығын)")
# Words that make a header a resource statement / summary rather than an item table.
_RESOURCE = re.compile(r"(ресурс|материал|машин|трудов)")
_SUMMARY = re.compile(r"(глав|объект|сводн|смет[аы]?\b|документ|затрат.{0,3}всего)")


def norm_header(text: str) -> str:
    return _STRIP.sub("", text.lower().replace("ё", "е"))


def _role_exact(text: str) -> str | None:
    t = norm_header(text)
    t = t.replace("сметная", "").replace("сметные", "").replace("сметн", "").replace("сметалық", "")
    if not t or _LABOUR_INTENSITY.search(t):
        return None  # "Нормативная трудоемкость" is a labour-hours column, not a shifr column
    cost = bool(_COST.search(t))
    if _DESCRIPTION.search(t) and not (cost and _COST.match(t)):
        return "description"
    if _QUANTITY_FIRST.match(t):  # "Количество" with a group caption glued behind it
        return "quantity"
    if cost and _PER_UNIT.search(t) and "общ" not in t and "жалпы" not in t:
        return "unit_price"
    if cost and _TOTAL_WORD.search(t):
        return "line_total"
    if _UNIT.search(t):
        return "unit"
    if _QUANTITY.search(t):
        return "quantity"
    if re.match(r"^(цена|бағасы|баға)", t):
        return "unit_price"
    if re.match(r"^(сумма|сомасы|стоимость|құны|жалпықұны|итого|всего)", t):
        return "line_total"
    if re.fullmatch(r"№?рс№", t) or re.fullmatch(r"№рс", t):
        return "row_no"  # the KZ row-number caption (r/s No), not the resource code column
    if _CODE.search(t):
        return "code"
    if _UNIT_ANY.search(t):
        return "unit"
    if _ROW_NO.search(t):
        return "row_no"
    return None


_HEADER_WORDS = (
    # Stems, not words: a case form ("единицы", "стоимости") is an exact reading and must never be
    # "repaired" into another form. The anchor of a table header word is the table itself, because
    # a header row needs three distinct roles (``is_header_roles``).
    "наименован", "атауы", "описан", "сипаттам", "содержан", "шифр", "обоснован", "негіздем",
    "нормативн", "единиц", "измерен", "өлшем", "бірлік", "количеств", "колич", "көлем", "объем",
    "саны", "стоимост", "цена", "бағасы", "құны", "сумма", "сомасы", "итого", "всего", "барлығы",
    "жиыны", "жалпы", "позици",
)  # fmt: skip
# Truncated stems match any longer word of the family, so an edit-distance reading of them would
# turn unrelated words ("норматива") into headers: folded readings only.
_TRUNCATED_STEMS = frozenset({"нормативн", "колич", "көлем", "объем", "саны"})
HEADER_VOCAB = Vocab(
    Keyword((w,), "header", "table_header", fuzzy=w not in _TRUNCATED_STEMS and len(w) >= 6)
    for w in _HEADER_WORDS
)
_LABEL_WORDS = ("итого", "всего", "барлығы", "жиыны", "жалпы", "ндс", "ққс", "раздел",
                "разделу", "главе", "глава", "этап", "бөлім", "тарау", "бойынша")  # fmt: skip
LABEL_VOCAB = Vocab(Keyword((w,), "label", "line_start", fuzzy=len(w) >= 6) for w in _LABEL_WORDS)


@lru_cache(maxsize=16384)
def header_role_ex(text: str) -> tuple[str | None, str | None]:
    """Column role of a header text and the match flag: ``(role, None)`` for an exact reading,
    ``(role, "match:folded" | "match:fuzzy")`` when only a tolerant reading (look-alike letters,
    OCR confusions, letter-spaced or hyphen-split words) maps it, ``(None, None)`` otherwise.
    Exact wins: the tolerant readings are tried only when the exact one finds nothing."""
    role = _role_exact(text)
    if role is not None or not any(c.isalpha() for c in text):
        return role, None
    for mode in ("folded", "fuzzy"):
        fixed, flag = repair_string(text, HEADER_VOCAB, mode)
        if flag is None:
            continue
        role = _role_exact(fixed)
        if role is not None:
            return role, flag
    return None, None


def header_role(text: str) -> str | None:
    """Column role of a header text (one or several joined header lines)."""
    return header_role_ex(text)[0]


def is_row_number_header(text: str) -> bool:
    return bool(_ROW_NO_ONLY.match(norm_header(text)))


def header_kind(texts: list[str]) -> str:
    """Table class from the joined header texts: item | quantity_statement | resource | summary.

    Only ``item`` (quantity with price or total) and ``quantity_statement`` (quantity without
    price) yield BoQ lines; resource statements and cost summaries have a different schema."""
    roles = {header_role(t) for t in texts}
    joined = norm_header(" ".join(texts))
    desc = next((norm_header(t) for t in texts if header_role(t) == "description"), "")
    if "quantity" not in roles:
        return "summary"
    if re.search(r"ресурс", desc) or re.search(r"ведомостьресурс", joined):
        return "resource"
    if roles & {"unit_price", "line_total"}:
        return "item"
    return "quantity_statement"


_SUMMARY_SUBJECT = re.compile(r"(глав|объект|частей|сводн|номерасмет|сметирасчет|тарау|нысан)")
_NOT_A_COST_SUMMARY = re.compile(r"(ресурс|шифр|обоснован|единиц|измер|колич|колво)")
_THOUSAND = re.compile(r"(тыс|мың)")
_CURRENCY = re.compile(r"(тенге|теңге|тнг|тг)")


def is_cost_summary(texts: list[str]) -> bool:
    """A cost summary (сводный сметный расчет, объектная смета): chapters / objects / estimates
    with cost columns and no codes, units or quantities. Resource statements are not."""
    joined = norm_header(" ".join(texts))
    roles = {header_role(t) for t in texts}
    return (
        "description" in roles
        and bool(roles & {"line_total", "unit_price"} or _COST.search(joined))
        and bool(_SUMMARY_SUBJECT.search(joined))
        and not _NOT_A_COST_SUMMARY.search(joined)
    )


def is_thousand_unit(texts: list[str]) -> bool:
    """The header states the amounts in thousands of tenge (``тыс. тенге``). The values are
    never rescaled; the flag tells the reader what the number means."""
    joined = norm_header(" ".join(texts))
    return bool(_THOUSAND.search(joined) and _CURRENCY.search(joined))


# A standalone unit note ("(в тыс. тенге)", "Единица измерения: тыс. тенге", "мың теңге"): the whole
# line says it and nothing else. A stamp sentence that merely mentions a sum in thousands
# ("Сметная стоимость 721,017 тыс. тенге") states one figure, not the unit of the table.
_THOUSAND_NOTE = re.compile(
    r"^[\s(\[]*(?:(?:единиц[аы]\s+измерения|өлшем\s+бірлігі|сумма|суммы|сомасы)\s*[:\-–]?\s*)?"
    r"(?:в\s+)?(?:тыс|мың)\.?\s*(?:тенге|теңге|тнг|тг)\.?[\s)\].]*$",
    re.IGNORECASE,
)


def is_thousand_unit_note(line: str) -> bool:
    """The whole line is a unit note stating thousands of tenge."""
    return _THOUSAND_NOTE.match(line.lower().replace("ё", "е")) is not None


def is_header_roles(roles: set[str]) -> bool:
    """A header needs at least three distinct roles, one of them quantity or line_total."""
    return len(roles) >= 3 and bool(roles & {"quantity", "line_total"})


# --- row labels (totals, sections) -------------------------------------------------------

_VAT = re.compile(r"ндс|ққс")
_TOTAL = re.compile(r"итого|всего|барлығы|жиыны|жиын|жалпы")
_WITHOUT_VAT = re.compile(r"без\s*ндс|ққс[\s-]*сыз")
_SECTION_TOTAL = re.compile(
    r"по\s+разделу|раздел\w*\s+бойынша|бөлім\s+бойынша|тарау\s+бойынша|по\s+главе"
)
SECTION_RE = re.compile(
    r"^\s*(?:раздел|глава|этап|\d+[-\s]*(?:бөлім|бөлімі)|бөлім)\b", re.IGNORECASE
)


@lru_cache(maxsize=16384)
def repair_label(label: str) -> tuple[str, str | None]:
    """Tolerant reading of a row label (look-alike letters, OCR confusions, letter-spaced words):
    ``(repaired label, match flag)`` or ``(label, None)`` when nothing needed repair."""
    if not any(c.isalpha() for c in label):
        return label, None
    for mode in ("folded", "fuzzy"):
        fixed, flag = repair_string(label, LABEL_VOCAB, mode)
        if flag is not None:
            return fixed, flag
    return label, None


def classify_label(label: str) -> str | None:
    """Row kind from a non-numeric label: subtotal | total | vat | total_with_vat | None."""
    return classify_label_ex(label)[0]


def classify_label_ex(label: str) -> tuple[str | None, str | None]:
    """``classify_label`` plus the match flag of a tolerant reading (exact reading first)."""
    kind = _classify_exact(label)
    if kind is not None:
        return kind, None
    fixed, flag = repair_label(label)
    if flag is None:
        return None, None
    kind = _classify_exact(fixed)
    return (kind, flag) if kind is not None else (None, None)


def _classify_exact(label: str) -> str | None:
    s = label.lower().replace("ё", "е")
    has_vat = bool(_VAT.search(s))
    has_total = bool(_TOTAL.search(s))
    if has_total and _SECTION_TOTAL.search(s):
        return "subtotal"
    if has_total and (not has_vat or _WITHOUT_VAT.search(s)):
        return "total"
    if has_total and has_vat:
        return "total_with_vat"
    if has_vat:
        return "vat"
    return None


def is_section_label(label: str) -> bool:
    return is_section_label_ex(label)[0]


def is_section_label_ex(label: str) -> tuple[bool, str | None]:
    """Section heading test plus the match flag of a tolerant reading (exact reading first)."""
    if SECTION_RE.match(label):
        return True, None
    fixed, flag = repair_label(label)
    if flag is not None and SECTION_RE.match(fixed):
        return True, flag
    return False, None


def total_start_label(label: str, pattern: re.Pattern[str]) -> tuple[str | None, str | None]:
    """``(label, None)`` when ``pattern`` matches the label as written, ``(repaired label, flag)``
    when only the tolerant reading matches, else ``(None, None)``."""
    if pattern.match(label):
        return label, None
    fixed, flag = repair_label(label)
    if flag is not None and pattern.match(fixed):
        return fixed, flag
    return None, None
