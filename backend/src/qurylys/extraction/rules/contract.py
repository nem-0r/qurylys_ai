"""Deterministic contract field extraction for Russian and Kazakh text.

Pure functions: pages (``PageText``) in, ``ExtractedField`` list out. Every field is either
found with evidence or explicitly ``not_found``; nothing is guessed. First page with a match
wins; within a page the first match wins.
"""

# ruff: noqa: RUF001
from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from qurylys.extraction.models import Evidence, ExtractedField, FieldStatus
from qurylys.extraction.rules.normalize import (
    DATE_RE,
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
ORG = rf"(?P<org>(?P<form>{LEGAL_FORMS})\s*[{_QO}](?P<name>[^{_QC}\n]{{2,120}})[{_QC}])"

CONTRACT_WORD = r"(?:договор\w*|шарт\w*)"
NUMBER_RE = re.compile(
    rf"{CONTRACT_WORD}[^\n№]{{0,60}}?(?:№|N[oо]\.?)\s*(?P<num>[{_WORD}0-9][{_WORD}0-9\-/._]*)",
    FLAGS,
)

AMOUNT_LABEL = (
    r"(?:общая\s+(?:стоимость|сумма)|цена\s+договора|сумма\s+договора|стоимость\s+(?:работ|договора)"
    r"|жалпы\s+(?:құны|сомасы|бағасы)|шарттың\s+(?:сомасы|бағасы|құны)|шарт\s+бағасы)"
)
AMOUNT_NUM = r"\d{1,3}(?:[ .,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d+)?"
AMOUNT_RE = re.compile(rf"{AMOUNT_LABEL}[^\d\n]{{0,80}}?(?P<amt>{AMOUNT_NUM})", FLAGS)
CURRENCY_RE = re.compile(r"^[^\d]{0,100}?(?P<cur>тенге|теңге|тг\b\.?|₸|KZT)", FLAGS)

DEADLINE_LABEL = (
    r"(?:срок\s+(?:выполнения|завершения|окончания)(?:\s+(?:работ|договора))?"
    r"|окончание\s+работ|завершить\s+работы\s+до"
    r"|орындау\s+мерзімі|аяқтау\s+мерзімі|жұмыстарды\s+аяқтау\s+мерзімі)"
)
DURATION_RE = re.compile(
    r"(?P<n>\d{1,4})\s*(?:\([^)\n]{0,60}\)\s*)?"
    r"(?P<q>календарн\w*|рабоч\w*|күнтізбелік|жұмыс)?\s*"
    r"(?P<u>дн\w*|месяц\w*|күн\w*|ай\b)",
    FLAGS,
)

ROLES: dict[str, tuple[str, str]] = {
    "customer": (r"заказчик|тапсырыс\s+беруші", "customer"),
    "contractor": (r"подрядчик|мердігер", "contractor"),
}


@dataclass(frozen=True)
class _Hit:
    page: PageText
    start: int
    end: int
    raw: str
    rule_id: str
    normalized: str | dict[str, Any]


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


def _field(name: str, vtype: str, hit: _Hit | None) -> ExtractedField:
    if hit is None:
        return ExtractedField.not_found(name, vtype)
    return ExtractedField(
        field_name=name,
        value_type=vtype,
        status=FieldStatus.FOUND,
        raw_value=hit.raw,
        normalized_value=hit.normalized,
        rule_id=hit.rule_id,
        evidence=_evidence(hit),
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
    return _Hit(page, start, start + len(num), num, "contract_number.v1", num)


def _find_date_in(page: PageText, lo: int, hi: int, rule_id: str) -> _Hit | None:
    for m in DATE_RE.finditer(page.text, lo, hi):
        d = date_from_match(m)
        if d is not None:
            return _Hit(page, m.start(), m.end(), m.group(0), rule_id, d.isoformat())
    return None


def _find_date(page: PageText, number_hit: _Hit | None) -> _Hit | None:
    # Preferred: the date next to the contract number header.
    if number_hit is not None and number_hit.page is page:
        hit = _find_date_in(
            page,
            number_hit.end,
            min(len(page.text), number_hit.end + 200),
            "contract_date.after_number.v1",
        )
        if hit:
            return hit
    return _find_date_in(page, 0, len(page.text), "contract_date.first_in_page.v1")


# ----------------------------------------------------------------------------- amount / currency


def _find_amount(page: PageText) -> tuple[_Hit | None, _Hit | None]:
    for m in AMOUNT_RE.finditer(page.text):
        value = parse_amount(m.group("amt"))
        if value is None:
            continue
        amt = _Hit(
            page,
            m.start("amt"),
            m.end("amt"),
            m.group("amt"),
            "total_amount.v1",
            format_decimal(value),
        )
        cm = CURRENCY_RE.match(page.text[m.end("amt") : m.end("amt") + 120])
        cur: _Hit | None = None
        if cm:
            s = m.end("amt") + cm.start("cur")
            raw = cm.group("cur")
            cur = _Hit(page, s, s + len(raw), raw, "currency.v1", "KZT")
        return amt, cur
    return None, None


# ----------------------------------------------------------------------------- parties


def _party_hit(page: PageText, m: re.Match[str], rule_id: str) -> _Hit:
    form = m.group("form").upper()
    name = m.group("name").strip()
    return _Hit(
        page,
        m.start("org"),
        m.end("org"),
        m.group("org"),
        rule_id,
        {"legal_form": form, "name": name},
    )


def _find_party(page: PageText, role_pattern: str) -> _Hit | None:
    labelled = re.compile(rf"(?:{role_pattern})\s*[:\-–—]\s*{ORG}", FLAGS)
    m = labelled.search(page.text)
    if m:
        return _party_hit(page, m, "party.label.v1")
    defined = re.compile(
        rf"{ORG}[^{_QO}{_QC}]{{0,120}}?(?:в\s+дальнейшем|бұдан\s+әрі)\s*[{_QO}]?\s*"
        rf"(?:{role_pattern})",
        FLAGS,
    )
    m = defined.search(page.text)
    if m:
        return _party_hit(page, m, "party.defined_as.v1")
    return None


# ----------------------------------------------------------------------------- deadline


def _find_deadline(page: PageText) -> _Hit | None:
    for lm in re.finditer(DEADLINE_LABEL, page.text, FLAGS):
        lo, hi = lm.end(), min(len(page.text), lm.end() + 160)
        window = page.text[lo:hi]
        dm = next((m for m in DATE_RE.finditer(window) if date_from_match(m)), None)
        um = DURATION_RE.search(window)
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
        if um:
            q = (um.group("q") or "").lower()
            u = um.group("u").lower()
            if u.startswith(("месяц", "ай")):
                unit = "month"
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
    for page in pages:
        amount_hit, currency_hit = _find_amount(page)
        if amount_hit:
            break

    customer = _first(pages, lambda p: _find_party(p, ROLES["customer"][0]))
    contractor = _first(pages, lambda p: _find_party(p, ROLES["contractor"][0]))
    deadline = _first(pages, _find_deadline)

    return [
        _field("contract_number", "string", number),
        _field("contract_date", "date", date_hit),
        _field("customer", "party", customer),
        _field("contractor", "party", contractor),
        _field("total_amount", "decimal", amount_hit),
        _field("currency", "currency", currency_hit),
        _field("completion_deadline", "deadline", deadline),
    ]
