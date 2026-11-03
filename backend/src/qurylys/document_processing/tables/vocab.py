"""RU/KZ header and row-label vocabulary for BoQ tables."""

# ruff: noqa: RUF001
from __future__ import annotations

import re

ROLES = ("code", "description", "unit", "quantity", "unit_price", "line_total")

_STRIP = re.compile(r"[\s.,;:()/\\\-_–—]+")

# Checked in this order against the normalized header text (lowercase, no spaces/punctuation).
_ROLE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("unit", re.compile(r"^(едизм|единица|едизмер|өлшбір|өлшембір|өлш)")),
    ("quantity", re.compile(r"^(колво|количество|кол$|саны|көлемі|объем)")),
    ("unit_price", re.compile(r"^(цена|бағасы|баға|стоимостьзаед|стоимостьед)")),
    ("line_total", re.compile(r"^(сумма|сомасы|стоимость|құны|жалпықұны|итого)")),
    ("description", re.compile(r"(наименован|атауы|атау|описан|сипаттам)")),
    ("code", re.compile(r"^(№|n$|no$|номер|код|шифр|поз|нөмір|пп|рс)")),
)


def norm_header(text: str) -> str:
    return _STRIP.sub("", text.lower().replace("ё", "е"))


def header_role(text: str) -> str | None:
    t = norm_header(text)
    if not t:
        return None
    for role, pat in _ROLE_PATTERNS:
        if pat.search(t):
            return role
    return None


def is_header_roles(roles: set[str]) -> bool:
    """A header needs at least three distinct roles, one of them quantity or line_total."""
    return len(roles) >= 3 and bool(roles & {"quantity", "line_total"})


# --- row labels (totals, sections) -------------------------------------------------------

_VAT = re.compile(r"ндс|ққс")
_TOTAL = re.compile(r"итого|всего|барлығы|жиыны|жиын|жалпы")
_WITHOUT_VAT = re.compile(r"без\s*ндс|ққс[\s-]*сыз")
_SECTION_TOTAL = re.compile(r"по\s+разделу|раздел\w*\s+бойынша|бөлім\s+бойынша|по\s+главе")
SECTION_RE = re.compile(
    r"^\s*(?:раздел|глава|этап|\d+[-\s]*(?:бөлім|бөлімі)|бөлім)\b", re.IGNORECASE
)


def classify_label(label: str) -> str | None:
    """Row kind from a non-numeric label: subtotal | total | vat | total_with_vat | None."""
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
    return bool(SECTION_RE.match(label))
