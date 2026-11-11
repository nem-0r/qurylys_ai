"""Deterministic contract field extraction for Russian and Kazakh text.

Pure functions: pages (``PageText``) in, ``ExtractedField`` list out. Every field is either
found with evidence or explicitly ``not_found``; nothing is guessed. First page with a match
wins; within a page the first match wins.
"""

# ruff: noqa: RUF001, RUF002, RUF003
from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from qurylys.extraction.models import Evidence, ExtractedField, FieldStatus
from qurylys.extraction.rules.normalize import (
    ABBREVIATED_FORMS,
    AMOUNT_MULTIPLIERS,
    DATE_RE,
    EXPANDED_FORMS,
    EXPANDED_FORMS_KK_POSTFIX,
    UNSUPPORTED_MULTIPLIERS,
    apply_multiplier,
    canonical_legal_form,
    clean_org_name,
    date_from_match,
    equivalent_legal_form,
    format_decimal,
    month_number,
    parse_amount,
    text_language,
)
from qurylys.extraction.rules.numwords import words_to_int
from qurylys.extraction.rules.text import PageText, PageView
from qurylys.extraction.rules.textnorm import FLAG_FOLDED, FLAG_FUZZY, page_view

FLAGS = re.IGNORECASE | re.UNICODE
_QO = '«"“„'
_QC = '»"”“'
_WORD = r"A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі"
LEGAL_FORMS = rf"(?:ТОО|ЖШС|АО|АҚ|ИП|ЖК|(?-i:{ABBREVIATED_FORMS}))"
# Both orders: ТОО «Название»  and  «Название» ЖШС.
ORG = (
    rf"(?P<org>(?<!\w)(?P<form>{LEGAL_FORMS})\s*[{_QO}](?P<name>[^{_QC}\n]{{2,120}})[{_QC}]"
    rf"|[{_QO}](?P<name2>[^{_QC}\n]{{2,120}})[{_QC}]\s*(?P<form2>{LEGAL_FORMS})(?!\w))"
)

CONTRACT_WORD = r"(?:договор\w*|контракт\w*|шарт\w*)"
_NUM_BODY = rf"[{_WORD}0-9][{_WORD}0-9\-/._]*"
# The number must follow the marker on the same line ('№\nАстана' is an empty number field).
NUMBER_RE = re.compile(
    rf"{CONTRACT_WORD}[^\n№]{{0,60}}?(?:№|N[oо]\.?)[ \t]*(?P<num>{_NUM_BODY})",
    FLAGS,
)
# 'Шартқа № 1 қосымша' / 'к договору Приложение №1': the number belongs to an annex.
_ANNEX_TAIL = re.compile(r"[\s\-–]*(?:қосымша|приложени|қосымш)", FLAGS)

AMOUNT_LABEL = (
    r"(?:общая\s+(?:стоимость|сумма)|цена\s+договора|сумма\s+договора|стоимость\s+(?:работ|договора)"
    r"|жалпы\s+(?:құны|сомасы|бағасы)|шарттың\s+(?:сомасы|бағасы|құны)|шарт\s+бағасы)"
)
# Numeric token. Digits must not touch the token on either side; the grouped alternative
# comes first so '1 250 000,50' is taken whole. ``_NL`` additionally tolerates a PDF line
# break inside the digit groups ('1 250\n000').
_SEP = r"[ '’.,]"
_DEC = r"(?:[.,]\d{1,2})?"
_NUM_GROUPED = rf"\d{{1,3}}(?:{_SEP}\d{{3}})+{_DEC}"
_NUM_GROUPED_NL = rf"\d{{1,3}}(?:(?:{_SEP}|[ ]?\n[ ]?)\d{{3}})+{_DEC}"
_NUM_PLAIN = r"\d+(?:[.,]\d+)?"
_TOK_START = r"(?<!\d)(?<!\d[.,])"
TOKEN_RE = re.compile(rf"{_TOK_START}(?:{_NUM_GROUPED}|{_NUM_PLAIN})(?!\d)")
TOKEN_NL_RE = re.compile(rf"{_TOK_START}(?:{_NUM_GROUPED_NL}|{_NUM_PLAIN})(?!\d)")
_DOTTED_RUN = re.compile(r"\d+(?:\.\d+){2,}")
_MALFORMED_TAIL = re.compile(r"[ '’]\d{3}(?!\d)|[.,]\d")
_PERCENT_TAIL = re.compile(r"[ \t]*(?:%|процент\w*|пайыз\w*)", FLAGS)
_CLAUSE_PREFIX = re.compile(
    r"(?<!\w)(?:п\.|пп\.|пункт\w*|подпункт\w*|стать\w*|ст\.|раздел\w*|глав\w*|приложени\w*"
    r"|тармақ\w*|бап\w*|қосымша\w*|№)\s*$",
    FLAGS,
)
_WORD_TAIL = re.compile(rf"[ \t]*(?P<w>[{_WORD}]+)\.?")
AMOUNT_LABEL_RE = re.compile(AMOUNT_LABEL + r"(?!\w)", FLAGS)
# 'Общая сумма, включая НДС, теңге' is a table column header, not an amount clause.
_HEADER_LABEL_TAIL = re.compile(r",?\s*(?:включая|в\s+том\s+числе|соның\s+ішінде)\s", FLAGS)
# '3% от суммы договора 339 633 тенге' is a guarantee/penalty share, not the contract total.
_PCT_BEFORE_LABEL = re.compile(r"(?:%|процент\w*|пайыз\w*)\s*(?:от\s+|-?\w*\s+){0,2}$", FLAGS)
_COLUMN_INDEX = re.compile(r"(?<![^\n])\d{1,2}[ \t]*\n")
_ID_LIKE_TAIL = re.compile(r"[-/]\d")
_DATE_UNIT_TAIL = re.compile(rf"[ \t]*(?:ж\.|жыл\w*|год\w*|г\.|(?P<m>[{_WORD}]+))", FLAGS)

_CURRENCIES: tuple[tuple[str, str], ...] = (
    (r"тенге\w*|теңге\w*|тг(?!\w)\.?|₸|KZT", "KZT"),
    (r"USD|\$|долл\w*|доллар\w*", "USD"),
    (r"EUR|€|евро", "EUR"),
    (r"RUB|₽|руб\w*", "RUB"),
)
CURRENCY_RE = re.compile(
    r"[ \t]*\n?[ \t]*(?:\([^)]{0,200}\)[ \t]*)?(?P<cur>"
    + "|".join(f"(?P<c{i}>{p})" for i, (p, _) in enumerate(_CURRENCIES))
    + r")(?!\w)",
    FLAGS,
)

DEADLINE_LABEL = (
    r"(?:срок\s+(?:выполнения|завершения|окончания)(?:\s+(?:работ|договора))?"
    r"|окончание\s+работ|завершить\s+работы\s+до"
    r"|орындау\s+мерзімі|аяқтау\s+мерзімі|жұмыстарды\s+аяқтау\s+мерзімі)"
)
DURATION_RE = re.compile(
    r"(?<![\d.,])(?P<n>\d{1,4})(?!\d)\s*(?:\([^)\n]{0,60}\)\s*)?"
    r"(?P<q>календарн\w*|рабоч\w*|күнтізбелік|жұмыс)?\s*"
    r"(?P<u>дн\w*|месяц\w*|күн\w*|ай\b|год\w*|лет\b|жыл\w*)",
    FLAGS,
)
# A condition ends at a blank line, ';', a sentence end before a capital, a numbered clause
# heading, or the start of another typical condition (warranty, payment, penalties).
_CLAUSE_END = re.compile(
    r"\n\s*\n|;|(?-i:[.!?]\s+(?=[A-ZА-ЯЁӘҒҚҢӨҰҮҺІ«\"“]))"
    r"|\n\s*(?:\d+(?:\.\d+)+\.?|\d+[.)])\s"
    r"|(?<!\w)(?:гаранти\w*|кепілдік\w*|оплат\w*|төлем\w*|пен[ия]\w*|неустойк\w*)(?!\w)",
    FLAGS,
)
_END_PREP = re.compile(r"(?<!\w)(?:до|по|не\s+позднее|не\s+позже)\s*[«\"“]?$", FLAGS)
_START_PREP = re.compile(r"(?<!\w)с\s*[«\"“]?$", FLAGS)
_END_POST = re.compile(r"[\s,]*(?:ж\.?\s*)?дейін", FLAGS)
_START_POST = re.compile(r"[\s,]*(?:ж\.?\s*)?бастап", FLAGS)

ROLES: dict[str, tuple[str, str]] = {
    "customer": (r"заказчик|тапсырыс\s+беруші", "customer"),
    "contractor": (
        r"генподрядчик|подрядчик|бас\s+мердігер|мердігер|поставщик|өнім\s+беруші|жеткізуші"
        r"|исполнитель|орындаушы",
        "contractor",
    ),
}
# Role words need word boundaries; 'Субподрядчик' / 'Қосалқы мердігер' are other roles.
_ROLE_PRE = r"(?<!\w)(?<!қосалқы )(?<!қосалқы\n)(?<!суб-)(?<!суб )"


# Latin letters that look like Cyrillic ones (OCR benchmark: 15/СМР-2025 read as 15/CMP-2025).
_LATIN_TO_CYRILLIC = {
    "A": "А", "B": "В", "C": "С", "E": "Е", "H": "Н", "K": "К", "M": "М", "O": "О",
    "P": "Р", "T": "Т", "X": "Х", "Y": "У",
    "a": "а", "c": "с", "e": "е", "o": "о", "p": "р", "x": "х", "y": "у",
}  # fmt: skip
HOMOGLYPH_FLAG = "homoglyph_suspected"


def homoglyph_candidate(token: str) -> str | None:
    """Cyrillic reading of ``token`` when it holds Latin look-alikes, else None.

    Meant for identifiers found in a Cyrillic context (a contract title in RU/KZ). A token is
    suspicious when it has at least one Latin letter and *every* Latin letter has a Cyrillic
    look-alike (``CMP``, ``C-МР``); a token with a Latin letter that has no look-alike (``D``,
    ``F``) is a genuine Latin identifier. The value is never rewritten by the extractor: the
    result is only a candidate for a reviewer.
    """
    latin = [ch for ch in token if ch.isascii() and ch.isalpha()]
    if not latin or any(ch not in _LATIN_TO_CYRILLIC for ch in latin):
        return None
    return "".join(_LATIN_TO_CYRILLIC.get(ch, ch) for ch in token)


@dataclass(frozen=True)
class _Hit:
    page: PageText
    start: int
    end: int
    raw: str
    rule_id: str
    normalized: str | dict[str, Any]
    anchor: int = -1  # start of the surrounding construct (e.g. the contract word of a header)
    flags: tuple[str, ...] = ()
    candidate: str | None = None


def _evidence(hit: _Hit) -> Evidence | None:
    bbox = hit.page.bbox_for(hit.start, hit.end)
    if bbox is None:
        return None
    start, end = hit.page.orig_range(hit.start, hit.end)  # a repaired view maps back
    return Evidence(
        page_no=hit.page.page_no,
        bbox=bbox,
        page_width=hit.page.width,
        page_height=hit.page.height,
        text_span=hit.page.orig_text(hit.start, hit.end),
        char_start=start,
        char_end=end,
    )


def _restore_original(hit: _Hit) -> tuple[str, str | dict[str, Any]]:
    """Raw and normalized value of ``hit`` read from the ORIGINAL text when the hit comes from a
    repaired matching view (a damaged keyword is never written into a stored value)."""
    page, raw, normalized = hit.page, hit.raw, hit.normalized
    if not isinstance(page, PageView):
        return raw, normalized
    span = page.text[hit.start : hit.end]
    if raw == span:
        raw = page.orig_text(hit.start, hit.end)
    if isinstance(normalized, str) and normalized == span:
        normalized = raw
    elif isinstance(normalized, dict) and isinstance(normalized.get("name"), str):
        name = normalized["name"]
        at = span.find(name)
        if at >= 0:
            original = page.orig_text(hit.start + at, hit.start + at + len(name))
            normalized = {**normalized, "name": clean_org_name(original)}
    return raw, normalized


def _field(name: str, vtype: str, hit: _Hit | None, reason: str | None = None) -> ExtractedField:
    if hit is None:
        return ExtractedField.not_found(name, vtype, reason)
    raw, normalized = _restore_original(hit)
    return ExtractedField(
        field_name=name,
        value_type=vtype,
        status=FieldStatus.FOUND,
        raw_value=raw,
        normalized_value=normalized,
        rule_id=hit.rule_id,
        evidence=_evidence(hit),
        flags=hit.flags,
        normalized_candidate=hit.candidate,
    )


def _first(pages: Sequence[PageText], finder: Callable[[PageText], _Hit | None]) -> _Hit | None:
    for page in pages:
        hit = finder(page)
        if hit is not None:
            return hit
    return None


# ----------------------------------------------------------------------------- number / date


SUPPLEMENT_FLAG = "supplementary_agreement"
# The header zone of a document: the head of the first page, or the head of the page where the
# electronic-document stamp ('#ID123') starts a new contract (bilingual files hold two copies).
_HEADER_ZONE = 900
_SUPP_HEADING = re.compile(r"дополнительн\w*\s+соглашени|қосымша\s+келісім", FLAGS)
# RU: 'Дополнительное соглашение / к договору о государственных закупках работ / № 230016/00 от ...'
_SUPP_BASE_RU = re.compile(
    rf"дополнительн\w*\s+соглашени\w*(?:[ \t]*(?:№|N[oо]\.?)[ \t]*{_NUM_BODY})?\s+"
    rf"к\s+(?:электронн\w+\s+)?(?:договор\w*|контракт\w*)"
    rf"[^№]{{0,160}}?(?:№|N[oо]\.?)[ \t]*(?P<num>{_NUM_BODY})",
    FLAGS,
)
# KK: '2023-03-14 № 230016/00 қосымша келісім'  and
#     '... арналған 2026 жылғы 04 қыркүйектегі № 0601/00 электрондық шартқа\n№ 1 қосымша келісім'
_SUPP_BASE_KK = re.compile(
    rf"(?:№|N[oо]\.?)[ \t]*(?P<num>{_NUM_BODY})\s+(?:электрондық\s+)?(?:шартқа\s*"
    rf"(?:№|N[oо]\.?)[ \t]*{_NUM_BODY}\s+)?қосымша\s+келісім",
    FLAGS,
)
# '... Договора о государственных закупках работ № 23/46 от 2023-06-23 (далее – Договор)'
_SUPP_BASE_REF = re.compile(
    rf"{CONTRACT_WORD}[^\n№]{{0,80}}?(?:№|N[oо]\.?)[ \t]*(?P<num>{_NUM_BODY})"
    r"[^()№]{0,50}\(\s*(?:далее|бұдан\s+әрі)",
    FLAGS,
)
# Own number of the document, printed right under the electronic-document stamp.
_ID_NUMBER = re.compile(rf"#ID\d+[ \t]*\n[ \t]*(?:№|N[oо]\.?)[ \t]*(?P<num>{_NUM_BODY})", FLAGS)


def _number_hit(
    page: PageText, m: re.Match[str], rule_id: str, *, anchor: bool, supplement: bool = False
) -> _Hit | None:
    num = m.group("num").rstrip(".-/_")
    if not any(ch.isdigit() for ch in num):
        return None  # 'б/н' (no number), a city name after an empty '№' field, ...
    start = m.start("num")
    if _ANNEX_TAIL.match(page.text, start + len(num)):
        return None
    candidate = homoglyph_candidate(num)
    flags = ((HOMOGLYPH_FLAG,) if candidate else ()) + ((SUPPLEMENT_FLAG,) if supplement else ())
    return _Hit(
        page, start, start + len(num), num, rule_id, num,
        anchor=m.start() if anchor else -1, flags=flags, candidate=candidate,
    )  # fmt: skip


def _header_zones(page: PageText, *, first_page: bool) -> list[tuple[int, int]]:
    zones: list[tuple[int, int]] = []
    if first_page:
        zones.append((0, min(len(page.text), _HEADER_ZONE)))
    for m in re.finditer(r"#ID\d+", page.text):
        zones.append((m.start(), min(len(page.text), m.start() + _HEADER_ZONE)))
    return zones


def is_supplementary_agreement(pages: Sequence[PageText]) -> bool:
    """True when a document header announces a supplementary agreement (not a body mention)."""
    for i, page in enumerate(pages):
        for lo, hi in _header_zones(page, first_page=i == 0):
            if _SUPP_HEADING.search(page.text, lo, hi):
                return True
    return False


def _find_supplement_base(pages: Sequence[PageText]) -> _Hit | None:
    """Number of the BASE contract named by a supplementary agreement's heading."""
    patterns = ((_SUPP_BASE_RU, "contract_number.supplement_base.v1"),
                (_SUPP_BASE_KK, "contract_number.supplement_base.v1"))  # fmt: skip
    for pattern, rule_id in patterns:
        for i, page in enumerate(pages):
            for lo, hi in _header_zones(page, first_page=i == 0):
                m = pattern.search(page.text, lo, hi)
                if m:
                    hit = _number_hit(page, m, rule_id, anchor=False, supplement=True)
                    if hit:
                        return hit
    for page in pages:
        m = _SUPP_BASE_REF.search(page.text)
        if m:
            hit = _number_hit(page, m, "contract_number.supplement_ref.v1", anchor=False,
                              supplement=True)  # fmt: skip
            if hit:
                return hit
    return None


def _find_number(page: PageText) -> _Hit | None:
    for m in NUMBER_RE.finditer(page.text):
        hit = _number_hit(page, m, "contract_number.v1", anchor=True)
        if hit:
            return hit
    return None


def _find_header_number(page: PageText) -> _Hit | None:
    m = _ID_NUMBER.search(page.text)
    if not m:
        return None
    return _number_hit(page, m, "contract_number.header.v1", anchor=True)


def _find_contract_number(pages: Sequence[PageText]) -> tuple[_Hit | None, str | None]:
    """Contract number: a supplement reports its BASE contract (flagged), a contract its own."""
    if is_supplementary_agreement(pages):
        base = _find_supplement_base(pages)
        if base is not None:
            return base, None
        return None, "supplement_base_number_not_found"
    hit = _first(pages, _find_header_number) or _first(pages, _find_number)
    return hit, None if hit else "no_contract_number_marker"


_NOT_CONCLUSION_PREP = re.compile(r"(?<!\w)(?:до|по|с|не\s+позднее|не\s+позже)\s*[«\"“]?$", FLAGS)
_CONCLUSION_CTX = re.compile(
    r"(?:(?<!\w)г\.\s*[\w\-]+|(?<!\w)қ\.\s*[\w\-]+|(?<!\w)заключ\w+|(?<!\w)подписан\w*"
    r"|(?<!\w)(?:договор\w*|шарт\w*)[^\n№]{0,60}?(?:№\s*[\w\-/.]+\s*)?от"
    r"|дата\s+(?:заключения|подписания|договора)|жасалған|жасалды|жасасқан)[\s,:\-–—]*$",
    FLAGS,
)


# 'ЗРК от 7 января 2003 года', '2003 жылғы 7 қаңтардағы N 370-II Заңы': dates of legal acts quoted
# in the electronic-document stamp or the preamble are not the contract date.
_LEGAL_ACT_BEFORE = re.compile(
    r"(?:зрк|закон\w*|заң\w*|постановлени\w*|приказ\w*|бұйрық\w*|распоряжени\w*|өкім\w*"
    r"|доверенност\w*|сенімхат\w*|положени\w*|ереже\w*|свидетельств\w*|куәлік\w*|письм\w*"
    r"|заявк\w*|регистрации|бик|иик|бин|иин|жск|банк\w*|протокол\w*|хаттама\w*)\W[^\n]{0,60}$",
    FLAGS,
)
_LEGAL_ACT_AFTER = re.compile(
    r"[\s,]*(?:№|N[oо]?\.?)\s*[\w\-/]+\s*(?:закон\w*|заң\w*|приказ\w*|бұйрық\w*|постановлени\w*"
    r"|қаулы\w*)"
    # '2024 жылғы 1 шілдедегі Қазақстан Республикасы Заңының': the act's name follows the date
    r"|\s*(?:[^\W\d_]+\s+){0,3}(?:заң\w*|закон\w*)(?!\w)",
    FLAGS,
)


def _line_start(text: str, pos: int) -> int:
    return text.rfind("\n", 0, pos) + 1


def _line_end(text: str, pos: int) -> int:
    e = text.find("\n", pos)
    return len(text) if e < 0 else e


def _find_date_in(
    page: PageText, lo: int, hi: int, rule_id: str, *, require_context: bool = False
) -> _Hit | None:
    text = page.text
    for m in DATE_RE.finditer(text, lo, hi):
        d = date_from_match(m)
        if d is None:
            continue
        prefix = text[max(_line_start(text, m.start()), m.start() - 40) : m.start()]
        if _NOT_CONCLUSION_PREP.search(prefix.rstrip()):
            continue  # a deadline / validity bound, not the signing date
        context = text[max(0, _line_start(text, m.start()) - 80, m.start() - 140) : m.start()]
        if _LEGAL_ACT_BEFORE.search(context) or _LEGAL_ACT_AFTER.match(text, m.end()):
            continue
        if require_context and (
            not _CONCLUSION_CTX.search(prefix)
            or re.match(r"[\s»\"]*(?:жыл\w*|года?)?\s*№", text[m.end() : m.end() + 20])
        ):
            continue
        return _Hit(page, m.start(), m.end(), m.group(0), rule_id, d.isoformat())
    return None


def _find_date(page: PageText, number_hit: _Hit | None) -> _Hit | None:
    text = page.text
    # 1. The contract header: from the start of its line to the end of the number's line (the
    #    date may stand on either side of the number); then a short, label-free next line.
    if number_hit is not None and number_hit.page is page and number_hit.anchor >= 0:
        lo = _line_start(text, number_hit.anchor)
        hi = _line_end(text, number_hit.end)
        hit = _find_date_in(page, lo, hi, "contract_date.after_number.v1")
        if hit:
            return hit
        nxt_end = _line_end(text, hi + 1) if hi < len(text) else hi
        nxt = text[hi + 1 : nxt_end]
        if (
            nxt.strip()
            and len(nxt) <= 100
            and not re.search(DEADLINE_LABEL + "|" + AMOUNT_LABEL, nxt, FLAGS)
        ):
            hit = _find_date_in(page, hi + 1, nxt_end, "contract_date.after_number.v1")
            if hit:
                return hit
    # 2. Elsewhere only with signing context ("г. Астана 15.03.2025", "заключен ..."). A bare
    #    first date of the page is never assumed to be the contract date.
    return _find_date_in(page, 0, len(text), "contract_date.first_in_page.v1", require_context=True)


_NUMBER_LINE = re.compile(rf"(?m)^[ \t]*(?:№|N[oо]\.?)[ \t]*{_NUM_BODY}[ \t]*$", FLAGS)
_DATE_LINE_TAIL = re.compile(r"[ \t]*(?:г\.?|года|жыл\w*|ж\.?)?[ \t]*$", FLAGS)


def _header_line_dates(page: PageText) -> list[_Hit]:
    """A line holding only a date within two lines after a stand-alone '№ number' header line."""
    text = page.text
    out: list[_Hit] = []
    for nm in _NUMBER_LINE.finditer(text):
        pos = nm.end()
        for _ in range(2):
            if pos >= len(text):
                break
            start = pos + 1
            end = _line_end(text, start)
            pos = end
            line = text[start:end]
            if not line.strip():
                continue
            dm = DATE_RE.fullmatch(line.strip(" \t"))
            if dm is None:
                m2 = DATE_RE.match(line.strip(" \t"))
                if m2 is None or not _DATE_LINE_TAIL.fullmatch(line.strip(" \t")[m2.end() :]):
                    break
                dm = m2
            d = date_from_match(dm)
            if d is None:
                break
            lead = len(line) - len(line.lstrip(" \t"))
            out.append(
                _Hit(page, start + lead + dm.start(), start + lead + dm.end(),
                     dm.group(0), "contract_date.header_line.v1", d.isoformat())
            )  # fmt: skip
            break
    return out


def _find_contract_date(
    pages: Sequence[PageText], number: _Hit | None, supplement: bool
) -> tuple[_Hit | None, str | None]:
    """The document's OWN date; dates of acts, protocols, powers of attorney and a supplement's
    base contract are never used. Conflicting header dates are not guessed."""
    flags = (SUPPLEMENT_FLAG,) if supplement else ()
    headers = [h for p in pages for h in _header_line_dates(p)]
    if headers:
        if len({h.normalized for h in headers}) > 1:
            return None, "ambiguous_contract_date"
        h = headers[0]
        return _Hit(h.page, h.start, h.end, h.raw, h.rule_id, h.normalized, flags=flags), None
    if supplement:  # the heading date ('2023-03-14 № 5 қосымша келісім') is the BASE contract's
        return None, "supplement_own_date_absent"
    ordered = list(pages)
    if number is not None:
        ordered.sort(key=lambda p: p is not number.page)
    hit = _first(ordered, lambda p: _find_date(p, number))
    return hit, None if hit else "no_contract_date_marker"


# ----------------------------------------------------------------------------- amount / currency


def _clause_end(text: str, lo: int, maxlen: int) -> int:
    """Absolute end offset of the condition that starts at ``lo`` (bounded by ``maxlen``)."""
    hi = min(len(text), lo + maxlen)
    m = _CLAUSE_END.search(text, lo, hi)
    return m.start() if m else hi


_CUR_WORD_RE = re.compile(
    r"(?<!\w)(?P<cur>" + "|".join(f"(?P<c{i}>{p})" for i, (p, _) in enumerate(_CURRENCIES)) + r")"
    r"(?!\w)",
    FLAGS,
)


def _currency_hit(page: PageText, cm: re.Match[str], rule_id: str) -> _Hit:
    code = next(_CURRENCIES[i][1] for i in range(len(_CURRENCIES)) if cm.group(f"c{i}"))
    return _Hit(page, cm.start("cur"), cm.end("cur"), cm.group("cur"), rule_id, code)


def _currency_after(page: PageText, pos: int) -> _Hit | None:
    cm = CURRENCY_RE.match(page.text, pos, min(len(page.text), pos + 260))
    if cm:
        return _currency_hit(page, cm, "currency.v1")
    # '7 702 400.00 (семь миллионов ... теңге ноль тиын) составляет': the words name the unit.
    pm = re.compile(r"[ \t]*\n?[ \t]*\((?P<words>[^()\d]{3,200})\)").match(page.text, pos)
    if pm:
        found = {
            code
            for w in _CUR_WORD_RE.finditer(pm.group("words"))
            for code in [next(c for i, (_, c) in enumerate(_CURRENCIES) if w.group(f"c{i}"))]
        }
        first = _CUR_WORD_RE.search(pm.group("words"))
        if first and len(found) == 1:
            off = pm.start("words")
            cm2 = _CUR_WORD_RE.search(page.text, off + first.start(), off + first.end() + 1)
            if cm2:
                return _currency_hit(page, cm2, "currency.amount_words.v1")
    return None


def _scan_amount(
    page: PageText, label_start: int, label_end: int
) -> tuple[_Hit | None, _Hit | None, str | None]:
    """First acceptable amount after a label: (amount, currency, rejection_reason)."""
    text = page.text
    if _HEADER_LABEL_TAIL.match(text, label_end):
        return None, None, "table_header_label"
    if _PCT_BEFORE_LABEL.search(text[max(0, label_start - 40) : label_start]):
        return None, None, "percentage_of_amount"
    end = _clause_end(text, label_end, 140)
    pos = label_end
    while True:
        dm = re.compile(r"\d").search(text, pos, end)
        if dm is None:
            return None, None, None
        start = dm.start()
        run = _DOTTED_RUN.match(text, start)
        if run and not re.fullmatch(r"\d{1,3}(?:\.\d{3})+", run.group(0)):
            pos = run.end()  # clause number such as 3.1.2
            continue
        tm = TOKEN_NL_RE.match(text, start, end)
        if tm and "\n" in tm.group(0) and not _tail_is_amount_unit(text, tm.end()):
            tm = TOKEN_RE.match(text, start, end)  # the line break was not inside the number
        elif tm is None:
            tm = TOKEN_RE.match(text, start, end)
        if tm is None:
            digits = re.compile(r"\d+").match(text, start)
            pos = digits.end() if digits else start + 1
            continue
        if _CLAUSE_PREFIX.search(text[max(label_end, start - 30) : start]):
            pos = tm.end()
            continue
        if _is_non_amount_token(text, start, tm.end()):
            pos = tm.end()
            continue
        tail = text[tm.end() : tm.end() + 6]
        if _MALFORMED_TAIL.match(tail):
            return None, None, "malformed_number"
        if _PERCENT_TAIL.match(text, tm.end()):
            return None, None, "percentage_not_amount"
        if (
            start > label_end
            and text[start - 1] in "-−–"
            and (start - 1 == label_end or not text[start - 2].isalnum())
        ):
            return None, None, "negative_amount"
        value = parse_amount(tm.group(0))
        if value is None:
            return None, None, "unparseable_number"
        amt_end = tm.end()
        wm = _WORD_TAIL.match(text, amt_end)
        if wm:
            word = wm.group("w").lower()
            if word in UNSUPPORTED_MULTIPLIERS:
                return None, None, "unsupported_multiplier"
            if word in AMOUNT_MULTIPLIERS:
                scaled = apply_multiplier(value, word)
                if scaled is None:  # pragma: no cover - guarded by the membership test
                    return None, None, "unsupported_multiplier"
                value, amt_end = scaled, wm.end()
        raw = text[start:amt_end]
        amt = _Hit(page, start, amt_end, raw, "total_amount.v1", format_decimal(value))
        return amt, _currency_after(page, amt_end), None


def _is_non_amount_token(text: str, start: int, end: int) -> bool:
    """Column indexes, identifiers ('004-011-431') and date parts are never a contract total."""
    token = text[start:end]
    if re.search(r"\d[-/]$", text[max(0, start - 2) : start]):
        return True  # tail of an identifier such as '004-011-431'
    line_alone = (start == 0 or text[start - 1] == "\n") and re.match(r"[ \t]*(?:\n|$)", text[end:])
    if re.fullmatch(r"\d{1,2}", token) and line_alone:
        return True
    if _ID_LIKE_TAIL.match(text, end):
        return True
    dm = _DATE_UNIT_TAIL.match(text, end)
    return bool(dm and (dm.group("m") is None or month_number(dm.group("m")) is not None))


def _tail_is_amount_unit(text: str, pos: int) -> bool:
    wm = _WORD_TAIL.match(text, pos)
    if wm and wm.group("w").lower() in AMOUNT_MULTIPLIERS:
        return True
    return CURRENCY_RE.match(text, pos, min(len(text), pos + 260)) is not None


_DEFINED_PRICE = re.compile(
    r"\(\s*(?:далее|бұдан\s+әрі)\s*[–—-]\s*(?:цена\s+договора|сумма\s+договора|общая\s+сумма"
    r"|шарт\s+бағасы|шарттың\s+(?:сомасы|бағасы))\s*\)",
    FLAGS,
)
_AMOUNT_WITH_WORDS = re.compile(
    rf"(?P<num>{_TOK_START}(?:{_NUM_GROUPED_NL}|{_NUM_PLAIN})(?!\d))[ \t]*\n?[ \t]*"
    r"\((?P<words>[^()\d]{3,250})\)"
)


def _find_defined_price(page: PageText) -> tuple[_Hit, _Hit | None] | None:
    """'1278107.72 (words), в том числе НДС 16% (далее – Цена Договора)': the defined price."""
    text = page.text
    for dm in _DEFINED_PRICE.finditer(text):
        lo = max(0, dm.start() - 420)
        last = None
        for m in _AMOUNT_WITH_WORDS.finditer(text, lo, dm.start()):
            last = m
        if last is None or "." in text[last.end() : dm.start()].replace(" ", ""):
            continue  # a sentence ends between the amount and its definition
        value = parse_amount(last.group("num"))
        if value is None:
            continue
        amt = _Hit(page, last.start("num"), last.end("num"), last.group("num"),
                   "total_amount.defined_as_price.v1", format_decimal(value))  # fmt: skip
        return amt, _currency_after(page, last.end("num"))
    return None


def _find_amount(page: PageText) -> tuple[_Hit | None, _Hit | None, str | None]:
    """First labelled amount on the page, preferring one whose currency is stated."""
    reason: str | None = None
    defined = _find_defined_price(page)
    if defined is not None and defined[1] is not None:
        return defined[0], defined[1], None
    weak: tuple[_Hit, _Hit | None] | None = None
    for lm in AMOUNT_LABEL_RE.finditer(page.text):
        amt, cur, why = _scan_amount(page, lm.start(), lm.end())
        if amt is not None and cur is not None:
            return amt, cur, None
        if amt is not None and weak is None:
            weak = (amt, cur)
        reason = reason or why
    if weak is not None:
        return weak[0], weak[1], None
    return None, None, reason


def _select_amount(pages: Sequence[PageText]) -> tuple[_Hit | None, _Hit | None, str | None]:
    """Document-level choice: first amount with a stated currency, else the first amount."""
    first: tuple[_Hit, _Hit | None] | None = None
    reason: str | None = None
    for page in pages:
        amt, cur, why = _find_amount(page)
        if amt is not None and cur is not None:
            return amt, cur, None
        if amt is not None and first is None:
            first = (amt, cur)
        reason = reason or why
    if first is not None:
        return first[0], first[1], None
    return None, None, reason


_TOTAL_COLUMN_CURRENCY = re.compile(
    r"(?:общая\s+сумма|жалпы\s+сома)(?:,\s*(?:включая|соның\s+ішінде)\s+(?:НДС|ҚҚС))?,\s*"
    r"(?P<cur>(?P<c0>тенге\w*|теңге\w*|тг(?!\w)\.?|₸|KZT))",
    FLAGS,
)


# Purchase annex: each lot row ends '(1)' <advance %> <row total>, all cells on their own lines.
_ANNEX_TOTAL_HEADER = re.compile(r"(?:общая\s+сумма|жалпы\s+сома),", FLAGS)
_ANNEX_ROW_TOTAL = re.compile(
    rf"\(\d+\)[ \t]*\n[ \t]*\d{{1,3}}[ \t]*\n[ \t]*"
    rf"(?P<tot>{_TOK_START}(?:{_NUM_GROUPED_NL}|{_NUM_PLAIN})(?!\d))[ \t]*(?:\n|$)"
)


def _find_annex_total(pages: Sequence[PageText]) -> tuple[_Hit | None, str | None]:
    """Total from the annex table when the prose states none and the table is unambiguous.

    Zero-valued lots are ignored; every annex copy (RU and KK) that has a non-zero lot must show
    the same single value, otherwise the total is not guessed (several lots would need a sum
    that has no single located source span).
    """
    found: list[tuple[PageText, re.Match[str], Decimal]] = []
    for page in pages:
        if _ANNEX_TOTAL_HEADER.search(page.text) is None:
            continue
        for m in _ANNEX_ROW_TOTAL.finditer(page.text):
            value = parse_amount(m.group("tot").replace("\n", " "))
            if value is not None and value != 0:
                found.append((page, m, value))
    if not found:
        return None, None
    per_page: dict[int, list[Decimal]] = {}
    for page, _, value in found:
        per_page.setdefault(page.page_no, []).append(value)
    if any(len(v) > 1 for v in per_page.values()):
        return None, "annex_multiple_lots"
    if len({v[0] for v in per_page.values()}) > 1:
        return None, "annex_copies_disagree"
    page, m, value = found[0]
    return _Hit(page, m.start("tot"), m.end("tot"), m.group("tot"),
                "total_amount.annex_total.v1", format_decimal(value)), None  # fmt: skip


def _find_total_column_currency(pages: Sequence[PageText]) -> _Hit | None:
    """Currency printed in the header of the 'total amount' column of the purchase annex."""
    for page in pages:
        m = _TOTAL_COLUMN_CURRENCY.search(page.text)
        if m:
            return _Hit(
                page,
                m.start("cur"),
                m.end("cur"),
                m.group("cur"),
                "currency.total_column.v1",
                "KZT",
            )
    return None


# ----------------------------------------------------------------------------- parties


def _party_hit(page: PageText, m: re.Match[str], rule_id: str) -> _Hit:
    form = (m.group("form") or m.group("form2")).upper()
    name = (m.group("name") or m.group("name2")).strip()
    return _Hit(
        page,
        m.start("org"),
        m.end("org"),
        m.group("org"),
        rule_id,
        {"legal_form": form, "name": name},
    )


_RU_FORM_RE = re.compile(
    rf"(?<!\w)(?P<form>{'|'.join(p for p, _ in EXPANDED_FORMS)}|(?-i:{ABBREVIATED_FORMS}))(?!\w)",
    FLAGS,
)
_KK_POSTFIX_RE = re.compile(
    rf"[ \t]*\n?[ \t]*(?P<form>{'|'.join(p for p, _ in EXPANDED_FORMS_KK_POSTFIX)}"
    rf"|(?-i:{ABBREVIATED_FORMS}))(?!\w)",
    FLAGS,
)
_PERSONAL_FORMS = frozenset({"ИП", "ЖК", "КХ", "ФХ"})
_RU_ANCHOR = re.compile(
    rf"именуем\w*[^{_QO}{_QC}]{{0,40}}?в\s+дальнейшем\s*[{_QO}]+\s*"
    rf"(?P<role>[^{_QC}]{{1,40}}?)\s*[{_QC}]",
    FLAGS,
)
_KK_ANCHOR = re.compile(
    rf"[{_QO}]+\s*(?P<role>[^{_QC}]{{1,40}}?)\s*[{_QC}]+\s*деп\s+(?:аталатын|аталынатын|аталған)",
    FLAGS,
)
_SIDE_CUT = re.compile(r"(?:с\s+одной|с\s+другой|бір|екінші)\s+сторон\w*\s*,?\s*(?:и\b)?", FLAGS)
_KK_SIDE_END = re.compile(r"тараптан", FLAGS)
_MAX_NAME = 260


def _role_of(role_text: str) -> str | None:
    """'customer' / 'contractor' for the quoted role word(s) of a definition, else None."""
    t = role_text.lower()
    found = {
        key
        for key, (pattern, _) in ROLES.items()
        if re.search(rf"{_ROLE_PRE}(?:{pattern})(?!\w)", t, FLAGS)
    }
    return found.pop() if len(found) == 1 else None


def _parse_quoted(text: str, pos: int, limit: int) -> tuple[int, int, int] | None:
    """Quoted name starting at/after ``pos``: (name_start, name_end, end_after_closing_quote).

    '« »' quotes nest ('«Государственная корпорация «Правительство для граждан»»'); a PDF may
    drop a closing quote, so an unbalanced name ends at the last '»' before ``limit``.
    Doubled straight quotes ('""Отдел ...района"') are one pair.
    """
    i = pos
    while i < limit and text[i] in " \t\n":
        i += 1
    if i >= limit or text[i] not in _QO:
        return None
    if text[i] == "«":
        depth = 0
        for j in range(i, min(limit, i + _MAX_NAME)):
            if text[j] == "«":
                depth += 1
            elif text[j] == "»":
                depth -= 1
                if depth == 0:
                    return i + 1, j, j + 1
        last = text.rfind("»", i, min(limit, i + _MAX_NAME))
        # one closing quote was dropped: the name keeps the last one, which closes the inner pair
        return (i + 1, last + 1, last + 1) if last > i else None
    n_open = 0
    while i + n_open < limit and text[i + n_open] in _QO:
        n_open += 1
    start = i + n_open
    close = re.compile(r"[\"”“»]+").search(text, start, min(limit, start + _MAX_NAME))
    if close is None or close.start() == start:
        return None
    return start, close.start(), close.start() + min(len(close.group(0)), n_open)


def _org_hit(
    page: PageText, form_start: int, form_text: str, name: tuple[int, int, int], rule_id: str
) -> _Hit:
    text = page.text
    return _Hit(
        page,
        form_start,
        name[2],
        text[form_start : name[2]],
        rule_id,
        {
            "legal_form": canonical_legal_form(form_text),
            "name": clean_org_name(text[name[0] : name[1]]),
        },
    )


def _org_in_window(page: PageText, lo: int, hi: int, rule_id: str) -> _Hit | None:
    """Earliest 'FORM «Name»' (RU form first) or '«Name» ФОРМА' (KK form after) in the window."""
    text = page.text
    best: _Hit | None = None
    for fm in _RU_FORM_RE.finditer(text, lo, hi):
        q = _parse_quoted(text, fm.end(), hi)
        if q is not None and fm.end() <= q[0]:
            best = _org_hit(page, fm.start(), fm.group("form"), q, rule_id)
            break
    i = lo
    while i < hi:
        if text[i] in _QO:
            q = _parse_quoted(text, i, hi)
            if q is None:
                i += 1
                continue
            pm = _KK_POSTFIX_RE.match(text, q[2], hi)
            if pm and (best is None or i < best.start):
                best = _org_hit(page, i, pm.group("form"), (q[0], q[1], pm.end()), rule_id)
                break
            i = q[2]
        else:
            i += 1
    return best


def _ru_party_before(page: PageText, anchor: re.Match[str], lo: int, rule_id: str) -> _Hit | None:
    """Party described BEFORE 'именуемый ... в дальнейшем «Роль»' (expanded or short forms)."""
    text = page.text
    seg_lo = max(lo, anchor.start() - 700)
    cut = None
    for cm in _SIDE_CUT.finditer(text, seg_lo, anchor.start()):
        cut = cm
    if cut is not None:
        seg_lo = cut.end()
    elif lo > 0:
        return None  # a second party must be introduced by 'с одной стороны и'
    for fm in list(_RU_FORM_RE.finditer(text, seg_lo, anchor.start()))[:3]:
        form = fm.group("form")
        q = _parse_quoted(text, fm.end(), anchor.start())
        if q is not None:
            tail = text[q[2] : anchor.start()]
            if len(tail) > 450 or ";" in tail or re.search(r"\.\s", tail):
                continue
            return _org_hit(page, fm.start(), form, q, rule_id)
        if canonical_legal_form(form) in _PERSONAL_FORMS:
            name = text[fm.end() : anchor.start()].rstrip(" \t\n,")
            if (
                1 <= len(name.split()) <= 6
                and re.fullmatch(rf"[ \t\n{_WORD}.'\-]+", name)
                and not re.search(r"\.\s+[A-ZА-Я]{2}", name)
            ):
                end = fm.end() + len(name)
                return _Hit(
                    page, fm.start(), end, text[fm.start() : end], rule_id,
                    {"legal_form": canonical_legal_form(form), "name": clean_org_name(name)},
                )  # fmt: skip
    return None


def _anchored_party(page: PageText, role: str) -> tuple[list[_Hit], bool]:
    """Parties defined with a role word in the preamble (RU 'именуемый ...' and KK 'деп аталатын'
    copies); second item: such a definition exists."""
    text = page.text
    seen = False
    hits: list[_Hit] = []
    ru_anchors = [m for m in _RU_ANCHOR.finditer(text) if _role_of(m.group("role")) is not None]
    prev_end = 0
    for m in ru_anchors:
        if _role_of(m.group("role")) == role:
            seen = True
            hit = _ru_party_before(page, m, prev_end, "party.defined_before.v2")
            if hit:
                hits.append(hit)
                break
        prev_end = m.end()
    for m in _KK_ANCHOR.finditer(text):
        if _role_of(m.group("role")) != role:
            continue
        seen = True
        hi = min(len(text), m.end() + 450)
        end = _KK_SIDE_END.search(text, m.end(), hi)
        hit = _org_in_window(page, m.end(), end.start() if end else hi, "party.defined_after.v2")
        if hit:
            hits.append(hit)
            break
    return hits, seen


def document_language(pages: Sequence[PageText]) -> str:
    """'ru' | 'kk' | 'mixed' | 'unknown' from the page texts (pages with both -> mixed)."""
    per_page = {text_language(p.text) for p in pages} - {"und"}
    if per_page == {"ru", "kk"}:
        return "mixed"
    if len(per_page) == 1:
        return per_page.pop()
    return "unknown"


def _choose_party(candidates: list[_Hit], language: str) -> _Hit:
    """Both language copies of one party: the document language wins; mixed or unknown
    documents take the first copy in reading order (page, offset)."""
    ordered = sorted(candidates, key=lambda h: (h.page.page_no, h.start))
    ru = next((h for h in ordered if h.rule_id == "party.defined_before.v2"), None)
    kk = next((h for h in ordered if h.rule_id == "party.defined_after.v2"), None)
    if (
        ru is not None
        and kk is not None
        and isinstance(ru.normalized, dict)
        and isinstance(kk.normalized, dict)
        and equivalent_legal_form(
            str(ru.normalized["legal_form"]), str(kk.normalized["legal_form"])
        )
    ):
        if language == "ru":
            return ru
        if language == "kk":
            return kk
    return ordered[0]


def _requisites_party(page: PageText, role_pattern: str) -> _Hit | None:
    """'Заказчик:' / 'Тапсырыс беруші:' label of the requisites block, organisation below it."""
    text = page.text
    label = re.compile(rf"{_ROLE_PRE}(?:{role_pattern})\s*:", FLAGS)
    other = re.compile(
        rf"{_ROLE_PRE}(?:{ROLES['customer'][0]}|{ROLES['contractor'][0]})\s*:", FLAGS
    )
    for m in label.finditer(text):
        hi = min(len(text), m.end() + 260)
        nxt = other.search(text, m.end(), hi)
        hit = _org_in_window(page, m.end(), nxt.start() if nxt else hi, "party.requisites.v1")
        if hit and not text[m.end() : hit.start].strip():  # banks etc. further down never count
            return hit
    return None


def _find_party(page: PageText, role_pattern: str) -> _Hit | None:
    role = rf"{_ROLE_PRE}(?:{role_pattern})(?!\w)"
    labelled = re.compile(rf"{role}\s*[:\-–—]\s*{ORG}", FLAGS)
    m = labelled.search(page.text)
    if m:
        return _party_hit(page, m, "party.label.v1")
    defined = re.compile(
        rf"{ORG}[^{_QO}{_QC}]{{0,120}}?(?:в\s+дальнейшем|бұдан\s+әрі)\s*[{_QO}]?\s*"
        rf"{role}",
        FLAGS,
    )
    m = defined.search(page.text)
    if m:
        return _party_hit(page, m, "party.defined_as.v1")
    return None


def _find_party_field(pages: Sequence[PageText], role: str) -> tuple[_Hit | None, str | None]:
    """Customer/contractor: legacy label rules, preamble definitions, then the requisites block.

    ``not_found`` carries a reason; a role defined with an unrecognised party form is never
    guessed from surrounding text.
    """
    pattern = ROLES[role][0]
    defined = False
    candidates: list[_Hit] = []
    for page in pages:  # preamble definitions are the most structured evidence
        hits, seen = _anchored_party(page, role)
        defined = defined or seen
        candidates.extend(hits)
    if candidates:
        return _choose_party(candidates, document_language(pages)), None
    hit = _first(pages, lambda p: _find_party(p, pattern))
    if hit:
        return hit, None
    hit = _first(pages, lambda p: _requisites_party(p, pattern))
    if hit:
        return hit, None
    return None, "party_form_not_recognized" if defined else "role_not_defined"


# ----------------------------------------------------------------------------- deadline


def _pick_deadline_date(window: str, dates: list[re.Match[str]]) -> re.Match[str] | None:
    """In a period 'с X до Y' the deadline is Y; a lone start date is not a deadline."""
    ends: list[re.Match[str]] = []
    others: list[re.Match[str]] = []
    for m in dates:
        pre = window[max(0, m.start() - 20) : m.start()].rstrip()
        post = window[m.end() : m.end() + 14]
        if _END_PREP.search(pre) or _END_POST.match(post):
            ends.append(m)
        elif not (_START_PREP.search(pre) or _START_POST.match(post)):
            others.append(m)
    if ends:
        return ends[0]
    return others[0] if others else None


# 'Срок выполнения работ: согласно Правилам от 1 октября 2020 года' / 'по графику': the clause
# points elsewhere; any date or duration after it belongs to the referenced document.
_REF_AFTER_LABEL = re.compile(
    r"[\s:–—\-]*(?:согласно|в\s+соответствии|по\s+графику|определя\w+|устанавлива\w+"
    r"|указан\w+\s+в|сәйкес|кесте\w*|график\w*)",
    FLAGS,
)
DEADLINE_BY_REFERENCE = "deadline_by_reference"


def _duration_value(m: re.Match[str]) -> dict[str, Any]:
    q = (m.group("q") or "").lower()
    u = m.group("u").lower()
    if u.startswith(("месяц", "ай")):
        unit = "month"
    elif u.startswith(("год", "лет", "жыл")):
        unit = "year"
    elif q.startswith(("рабоч", "жұмыс")):
        unit = "working_day"
    elif q.startswith(("календарн", "күнтізбелік")):
        unit = "calendar_day"
    else:
        unit = "day"
    return {"kind": "duration", "amount": int(m.group("n")), "unit": unit}


# Executor obligation 'провести экспертные работы ... в срок не превышающий 45 рабочих дней'.
_OBLIGATION = re.compile(
    r"(?<!\w)(?:выполнить|завершить|поставить|оказать|сдать|провести\s+\w+\s+работы"
    r"|выдать\s+экспертное\s+заключение)(?P<mid>[^;.]{0,160}?)(?<!\w)в\s+срок\s+"
    r"(?:не\s+(?:позднее|превышающий|более)\s+)?(?=\d)",
    FLAGS,
)
_PAYMENT_WORDS = re.compile(r"оплат\w*|платеж\w*|перечисл\w*|уплат\w*|аванс\w*", FLAGS)


def _find_obligation_deadline(page: PageText) -> _Hit | None:
    text = page.text
    for m in _OBLIGATION.finditer(text):
        if _PAYMENT_WORDS.search(m.group("mid")):
            continue
        dm = DURATION_RE.match(text, m.end())
        if dm is None or int(dm.group("n")) <= 0:
            continue
        return _Hit(
            page, dm.start(), dm.end(), dm.group(0),
            "completion_deadline.obligation.v1", _duration_value(dm),
        )  # fmt: skip
    return None


# Purchase annex ('Перечень закупаемых товаров(работ/услуг)'): the column 'Срок поставки по
# договору' is printed as a cell on its own line(s), after the numbered column header row.
_ANNEX_HEADER = re.compile(
    r"срок\s+поставки\s+по\s+договору"
    r"|шарт\s+бойынша\s+тауарларды\s+жеткізу,\s+жұмыстарды\s+орындау,\s+қызметтерді\s+көрсету"
    r"\s+мерзімі",
    FLAGS,
)
_CELL_PREFIX = re.compile(r"(?:в\s+течение|до)?", FLAGS)
_CELL_END = re.compile(r"[ \t]*(?:\n|$| со | с |после)", FLAGS)


def _annex_cells(page: PageText) -> list[tuple[str, _Hit]]:
    hm = _ANNEX_HEADER.search(page.text)
    if hm is None:
        return []
    text = page.text
    cells: list[tuple[str, _Hit]] = []
    for dm in DATE_RE.finditer(text, hm.end()):
        d = date_from_match(dm)
        line_start = _line_start(text, dm.start())
        if d is None or not _CELL_PREFIX.fullmatch(text[line_start : dm.start()].strip()):
            continue
        if not _CELL_END.match(text, dm.end()):
            continue
        value: dict[str, Any] = {"kind": "date", "date": d.isoformat()}
        hit = _Hit(
            page, dm.start(), dm.end(), dm.group(0), "completion_deadline.annex_column.v1", value
        )
        cells.append((str(value), hit))
    for um in DURATION_RE.finditer(text, hm.end()):
        line_start = _line_start(text, um.start())
        if not _CELL_PREFIX.fullmatch(text[line_start : um.start()].strip()):
            continue
        if not _CELL_END.match(text, um.end()):
            continue
        is_year = um.group("u").lower().startswith(("год", "лет", "жыл"))
        if int(um.group("n")) <= 0 or (is_year and int(um.group("n")) > 30):
            continue  # '2026 год' is a budget year, not a period
        value = _duration_value(um)
        hit = _Hit(
            page, um.start(), um.end(), um.group(0), "completion_deadline.annex_column.v1", value
        )
        cells.append((str(value), hit))
    return cells


def _find_annex_deadline(pages: Sequence[PageText]) -> tuple[_Hit | None, str | None]:
    """One consistent deadline over all annex copies (RU and KK); distinct values: ambiguous."""
    cells = [cell for page in pages for cell in _annex_cells(page)]
    if not cells:
        return None, None
    if len({key for key, _ in cells}) > 1:
        return None, "ambiguous_annex_deadlines"
    return cells[0][1], None


def _find_deadline_field(pages: Sequence[PageText]) -> tuple[_Hit | None, str | None]:
    notes: list[str] = []
    hit = _first(pages, lambda p: _find_deadline(p, notes))
    if hit is None:
        hit = _first(pages, _find_obligation_deadline)
    reason: str | None = None
    if hit is None:
        hit, reason = _find_annex_deadline(pages)
    if hit is not None:
        return hit, None
    if reason:
        return None, reason
    return None, notes[0] if notes else "no_deadline_marker"


def _is_year_number(m: re.Match[str]) -> bool:
    """'2020 жылғы' is a calendar year, not a 2020-year period."""
    return m.group("u").lower().startswith(("год", "лет", "жыл")) and int(m.group("n")) > 50


_REGULATION_WORDS = re.compile(
    r"приказ\w*|закон\w*|постановлен\w*|правил\w*|кодекс\w*|бұйрық\w*|заң\w*|қаулы\w*|қағида\w*",
    FLAGS,
)


def _is_regulation_date(window: str, m: re.Match[str]) -> bool:
    """A date that dates a legal act ('Правила от 1 октября 2020 года №301') is no deadline."""
    pre = window[max(0, m.start() - 90) : m.start()]
    return bool(_REGULATION_WORDS.search(pre) or re.match(r"\s*(?:№|N[oо]\.?)", window[m.end() :]))


def _find_deadline(page: PageText, notes: list[str] | None = None) -> _Hit | None:
    for lm in re.finditer(DEADLINE_LABEL, page.text, FLAGS):
        lo = lm.end()
        if _REF_AFTER_LABEL.match(page.text, lo):
            if notes is not None:
                notes.append(DEADLINE_BY_REFERENCE)
            continue
        hi = _clause_end(page.text, lo, 160)
        window = page.text[lo:hi]
        all_dates = [m for m in DATE_RE.finditer(window) if date_from_match(m)]
        regulation = [m for m in all_dates if _is_regulation_date(window, m)]
        if regulation:
            all_dates = [m for m in all_dates if m not in regulation]
            if notes is not None and not all_dates:
                notes.append(DEADLINE_BY_REFERENCE)
        dm = _pick_deadline_date(window, all_dates)
        um = next(
            (
                m
                for m in DURATION_RE.finditer(window)
                if not any(d.start() < m.end() and m.start() < d.end() for d in all_dates)
                and not _is_year_number(m)
            ),
            None,
        )
        if um is not None and int(um.group("n")) <= 0:
            um = None  # a zero duration is not a deadline
        if dm and (not um or dm.start() <= um.start()):
            d = date_from_match(dm)
            assert d is not None
            return _Hit(
                page,
                lo + dm.start(),
                lo + dm.end(),
                dm.group(0),
                "completion_deadline.date.v1",
                {"kind": "date", "date": d.isoformat()},
            )
        if um and not (all_dates and dm is None):
            return _Hit(
                page,
                lo + um.start(),
                lo + um.end(),
                um.group(0),
                "completion_deadline.duration.v1",
                _duration_value(um),
            )
    return None


# ----------------------------------------------------------------------------- public API


def extract_contract_fields(pages: Sequence[PageText]) -> list[ExtractedField]:
    """Run all contract rules over ``pages`` (in page order).

    Exact matching goes first. A field that is still ``not_found`` is retried on a repaired
    matching view (Kazakh/Latin look-alike folding, hyphen joins, letter-spaced words; then OCR
    edit-distance repairs of keywords) and, when found there, carries ``match:folded`` /
    ``match:fuzzy``. Values and evidence always come from the original text."""
    fields = _extract_exact(pages)
    for mode in ("folded", "fuzzy"):
        if all(f.status is FieldStatus.FOUND for f in fields):
            break
        views = [page_view(p, mode) for p in pages]
        if not any(views):
            continue
        alt = {
            f.field_name: f
            for f in _extract_exact([v or p for v, p in zip(views, pages, strict=True)])
        }
        merged: list[ExtractedField] = []
        for f in fields:
            a = alt.get(f.field_name)
            if f.status is FieldStatus.FOUND or a is None or a.status is not FieldStatus.FOUND:
                merged.append(f)
                continue
            # not found by the folded view, so a fuzzy-view hit depends on an edit-distance repair
            flag = FLAG_FUZZY if mode == "fuzzy" else FLAG_FOLDED
            merged.append(a.model_copy(update={"flags": (*a.flags, flag)}))
        fields = merged
    return _recheck_unqualified_duration(pages, fields)


_UNQUALIFIED_UNITS = frozenset({"day"})


def _recheck_unqualified_duration(
    pages: Sequence[PageText], fields: list[ExtractedField]
) -> list[ExtractedField]:
    """A duration read without a calendar/working qualifier may have lost it to OCR (``күн``
    typed ``кун``, ``күнтізбелік`` damaged): the exact reading then silently says ``day``. When a
    tolerant view of the text reads the same duration WITH a qualifier, that reading wins and is
    flagged; the exact (unqualified) one is kept only when no tolerant reading differs."""
    for i, f in enumerate(fields):
        nv = f.normalized_value
        if not (
            f.field_name == "completion_deadline"
            and f.status is FieldStatus.FOUND
            and isinstance(nv, dict)
            and nv.get("kind") == "duration"
            and nv.get("unit") in _UNQUALIFIED_UNITS
            and not f.flags
        ):
            continue
        for mode in ("folded", "fuzzy"):
            views = [page_view(p, mode) for p in pages]
            if not any(views):
                continue
            alt = {
                a.field_name: a
                for a in _extract_exact([v or p for v, p in zip(views, pages, strict=True)])
            }.get("completion_deadline")
            anv = alt.normalized_value if alt else None
            if (
                alt is not None
                and alt.status is FieldStatus.FOUND
                and isinstance(anv, dict)
                and anv != nv
                and anv.get("amount") == nv.get("amount")
            ):
                flag = FLAG_FUZZY if mode == "fuzzy" else FLAG_FOLDED
                fields[i] = alt.model_copy(update={"flags": (*alt.flags, flag)})
                break
    return fields


AMOUNT_WORDS_MISMATCH = "amount_words_mismatch"
NEEDS_REVIEW = "needs_review"
AMOUNT_WORDS_VALUE_PREFIX = "amount_words_value:"  # integer part read from the words
_WORDS_AFTER_AMOUNT = re.compile(r"[ \t]*\n?[ \t]*\((?P<words>[^()\d]{3,250})\)")


def _check_amount_words(hit: _Hit | None) -> _Hit | None:
    """Cross-check the digits of an amount with the amount in words printed after it. A mismatch
    keeps the value but flags it for review (OCR noise can turn 3 480 500,50 into 3480)."""
    if hit is None or not isinstance(hit.normalized, str):
        return hit
    m = _WORDS_AFTER_AMOUNT.match(hit.page.text, hit.end)
    if m is None:
        return hit
    spoken = words_to_int(m.group("words"))
    if spoken is None:
        return hit
    if spoken == int(Decimal(hit.normalized)):
        return hit
    return replace(
        hit,
        flags=(
            *hit.flags,
            AMOUNT_WORDS_MISMATCH,
            NEEDS_REVIEW,
            f"{AMOUNT_WORDS_VALUE_PREFIX}{spoken}",
        ),
    )


def _extract_exact(pages: Sequence[PageText]) -> list[ExtractedField]:
    number, number_reason = _find_contract_number(pages)
    date_hit, date_reason = _find_contract_date(pages, number, is_supplementary_agreement(pages))

    amount_hit, currency_hit, amount_reason = _select_amount(pages)
    if amount_hit is None:  # prose states no total: the purchase annex may
        amount_hit, annex_reason = _find_annex_total(pages)
        amount_reason = (
            amount_reason if amount_hit is not None or not annex_reason else annex_reason
        )
    amount_hit = _check_amount_words(amount_hit)
    if currency_hit is None:
        currency_hit = _find_total_column_currency(pages)

    customer, customer_reason = _find_party_field(pages, "customer")
    contractor, contractor_reason = _find_party_field(pages, "contractor")
    deadline, deadline_reason = _find_deadline_field(pages)

    return [
        _field("contract_number", "string", number, number_reason),
        _field("contract_date", "date", date_hit, date_reason),
        _field("customer", "party", customer, customer_reason),
        _field("contractor", "party", contractor, contractor_reason),
        _field("total_amount", "decimal", amount_hit, amount_reason),
        _field(
            "currency",
            "currency",
            currency_hit,
            None
            if currency_hit
            else amount_reason
            if amount_hit is None
            else "no_currency_after_amount",
        ),
        _field("completion_deadline", "deadline", deadline, deadline_reason),
    ]
