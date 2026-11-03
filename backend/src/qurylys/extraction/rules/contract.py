"""Deterministic contract field extraction for Russian and Kazakh text.

Pure functions: pages (``PageText``) in, ``ExtractedField`` list out. Every field is either
found with evidence or explicitly ``not_found``; nothing is guessed. First page with a match
wins; within a page the first match wins.
"""

# ruff: noqa: RUF001, RUF002, RUF003
from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from qurylys.extraction.models import Evidence, ExtractedField, FieldStatus
from qurylys.extraction.rules.normalize import (
    AMOUNT_MULTIPLIERS,
    DATE_RE,
    UNSUPPORTED_MULTIPLIERS,
    apply_multiplier,
    date_from_match,
    format_decimal,
    parse_amount,
)
from qurylys.extraction.rules.text import PageText

FLAGS = re.IGNORECASE | re.UNICODE
_QO = '«"“„'
_QC = '»"”“'
_WORD = r"A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі"
LEGAL_FORMS = r"(?:ТОО|ЖШС|АО|АҚ|ИП|ЖК)"
# Both orders: ТОО «Название»  and  «Название» ЖШС.
ORG = (
    rf"(?P<org>(?<!\w)(?P<form>{LEGAL_FORMS})\s*[{_QO}](?P<name>[^{_QC}\n]{{2,120}})[{_QC}]"
    rf"|[{_QO}](?P<name2>[^{_QC}\n]{{2,120}})[{_QC}]\s*(?P<form2>{LEGAL_FORMS})(?!\w))"
)

CONTRACT_WORD = r"(?:договор\w*|шарт\w*)"
NUMBER_RE = re.compile(
    rf"{CONTRACT_WORD}[^\n№]{{0,60}}?(?:№|N[oо]\.?)\s*(?P<num>[{_WORD}0-9][{_WORD}0-9\-/._]*)",
    FLAGS,
)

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
AMOUNT_LABEL_RE = re.compile(AMOUNT_LABEL, FLAGS)

_CURRENCIES: tuple[tuple[str, str], ...] = (
    (r"тенге|теңге|тг(?!\w)\.?|₸|KZT", "KZT"),
    (r"USD|\$|долл\w*", "USD"),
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
    "contractor": (r"подрядчик|мердігер", "contractor"),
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
    return Evidence(
        page_no=hit.page.page_no,
        bbox=bbox,
        page_width=hit.page.width,
        page_height=hit.page.height,
        text_span=hit.page.text[hit.start : hit.end],
        char_start=hit.start,
        char_end=hit.end,
    )


def _field(name: str, vtype: str, hit: _Hit | None, reason: str | None = None) -> ExtractedField:
    if hit is None:
        return ExtractedField.not_found(name, vtype, reason)
    return ExtractedField(
        field_name=name,
        value_type=vtype,
        status=FieldStatus.FOUND,
        raw_value=hit.raw,
        normalized_value=hit.normalized,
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


def _find_number(page: PageText) -> _Hit | None:
    m = NUMBER_RE.search(page.text)
    if not m:
        return None
    num = m.group("num").rstrip(".-/_")
    start = m.start("num")
    candidate = homoglyph_candidate(num)
    return _Hit(
        page, start, start + len(num), num, "contract_number.v1", num, anchor=m.start(),
        flags=(HOMOGLYPH_FLAG,) if candidate else (), candidate=candidate,
    )  # fmt: skip


_NOT_CONCLUSION_PREP = re.compile(r"(?<!\w)(?:до|по|с|не\s+позднее|не\s+позже)\s*[«\"“]?$", FLAGS)
_CONCLUSION_CTX = re.compile(
    r"(?:(?<!\w)г\.\s*[\w\-]+|(?<!\w)қ\.\s*[\w\-]+|(?<!\w)от|(?<!\w)заключ\w+|(?<!\w)подписан\w*"
    r"|дата\s+(?:заключения|подписания|договора)|жасалған|жасалды|жасасқан)[\s,:\-–—]*$",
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
        if require_context and not _CONCLUSION_CTX.search(prefix):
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


# ----------------------------------------------------------------------------- amount / currency


def _clause_end(text: str, lo: int, maxlen: int) -> int:
    """Absolute end offset of the condition that starts at ``lo`` (bounded by ``maxlen``)."""
    hi = min(len(text), lo + maxlen)
    m = _CLAUSE_END.search(text, lo, hi)
    return m.start() if m else hi


def _currency_after(page: PageText, pos: int) -> _Hit | None:
    cm = CURRENCY_RE.match(page.text, pos, min(len(page.text), pos + 260))
    if not cm:
        return None
    code = next(_CURRENCIES[i][1] for i in range(len(_CURRENCIES)) if cm.group(f"c{i}"))
    return _Hit(page, cm.start("cur"), cm.end("cur"), cm.group("cur"), "currency.v1", code)


def _scan_amount(page: PageText, label_end: int) -> tuple[_Hit | None, _Hit | None, str | None]:
    """First acceptable amount after a label: (amount, currency, rejection_reason)."""
    text = page.text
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


def _tail_is_amount_unit(text: str, pos: int) -> bool:
    wm = _WORD_TAIL.match(text, pos)
    if wm and wm.group("w").lower() in AMOUNT_MULTIPLIERS:
        return True
    return CURRENCY_RE.match(text, pos, min(len(text), pos + 260)) is not None


def _find_amount(page: PageText) -> tuple[_Hit | None, _Hit | None, str | None]:
    reason: str | None = None
    for lm in AMOUNT_LABEL_RE.finditer(page.text):
        amt, cur, why = _scan_amount(page, lm.end())
        if amt is not None:
            return amt, cur, None
        reason = reason or why
    return None, None, reason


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


def _find_deadline(page: PageText) -> _Hit | None:
    for lm in re.finditer(DEADLINE_LABEL, page.text, FLAGS):
        lo = lm.end()
        hi = _clause_end(page.text, lo, 160)
        window = page.text[lo:hi]
        all_dates = [m for m in DATE_RE.finditer(window) if date_from_match(m)]
        dm = _pick_deadline_date(window, all_dates)
        um = next(
            (
                m
                for m in DURATION_RE.finditer(window)
                if not any(d.start() < m.end() and m.start() < d.end() for d in all_dates)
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
            q = (um.group("q") or "").lower()
            u = um.group("u").lower()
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
            return _Hit(
                page,
                lo + um.start(),
                lo + um.end(),
                um.group(0),
                "completion_deadline.duration.v1",
                {"kind": "duration", "amount": int(um.group("n")), "unit": unit},
            )
    return None


# ----------------------------------------------------------------------------- public API


def extract_contract_fields(pages: Sequence[PageText]) -> list[ExtractedField]:
    """Run all contract rules over ``pages`` (in page order)."""
    number = _first(pages, _find_number)
    ordered = list(pages)
    if number is not None:  # look on the number's own page first
        ordered.sort(key=lambda p: p is not number.page)
    date_hit = _first(ordered, lambda p: _find_date(p, number))

    amount_hit = currency_hit = None
    amount_reason: str | None = None
    for page in pages:
        amount_hit, currency_hit, why = _find_amount(page)
        amount_reason = amount_reason or why
        if amount_hit:
            amount_reason = None
            break

    customer = _first(pages, lambda p: _find_party(p, ROLES["customer"][0]))
    contractor = _first(pages, lambda p: _find_party(p, ROLES["contractor"][0]))
    deadline = _first(pages, _find_deadline)

    return [
        _field("contract_number", "string", number),
        _field("contract_date", "date", date_hit),
        _field("customer", "party", customer),
        _field("contractor", "party", contractor),
        _field("total_amount", "decimal", amount_hit, amount_reason),
        _field(
            "currency",
            "currency",
            currency_hit,
            amount_reason
            if amount_hit is None
            else None
            if currency_hit
            else "no_currency_after_amount",
        ),
        _field("completion_deadline", "deadline", deadline),
    ]
