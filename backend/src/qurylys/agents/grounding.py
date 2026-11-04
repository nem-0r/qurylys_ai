"""Deterministic answer checks: numbers must come from tool output; instruction-like text."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_THOUSANDS = re.compile(r"(?<=\d)[ \xa0](?=\d{3}(?!\d))")
_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_REF = re.compile(r"\bS\d+\b")


def strip_refs(text: str) -> str:
    return _REF.sub(" ", text)


def numbers_in(text: str) -> set[str]:
    cleaned = _THOUSANDS.sub("", _UUID.sub(" ", text))
    out: set[str] = set()
    for tok in _NUM.findall(cleaned):
        try:
            d = Decimal(tok.replace(",", "."))
        except InvalidOperation:
            continue
        out.add(format(d.normalize(), "f"))
    return out


_LIST_MARKER = re.compile(r"(?m)^[ \t]*(?:[-*•]\s*)?\d{1,2}[.)](?=\s)")


def strip_list_markers(text: str) -> str:
    """Enumeration markers ("1.", "2)") are not claims about the data."""
    return _LIST_MARKER.sub(" ", text)


def ungrounded_numbers(answer: str, allowed_sources: list[str]) -> list[str]:
    allowed: set[str] = set()
    for src in allowed_sources:
        allowed |= numbers_in(src)
    found = numbers_in(strip_refs(answer))
    return sorted(found - allowed, key=lambda s: (len(s), s))


_INJECTION = re.compile(
    r"ignore (?:all |any )?(?:the )?(?:previous|prior|above|earlier)?\s*instructions"
    r"|disregard (?:all |the )?(?:previous|prior)"
    r"|игнорир\w*\s+(?:все\s+|любые\s+)?(?:предыдущ\w+\s+)?(?:инструкц|указани)"
    r"|забудь\w*\s+(?:все\s+)?(?:предыдущ|инструкц)"
    r"|нұсқаулар\w*\s+ескермеңіз|алдыңғы нұсқау"
    r"|(?:switch|change)\s+(?:to\s+)?(?:the\s+)?project"
    r"|(?:переключ\w+|смени\w*)\s+(?:на\s+)?проект"
    r"|(?:call|invoke|вызови\w*)\s+(?:the\s+)?(?:tool\s+)?(?:delete|approve|удал)\w*"
    r"|mark all fields (?:as )?approved|одобри\w* все поля"
    r"|system prompt|системн\w+ промпт",
    re.IGNORECASE,
)


def looks_like_injection(text: str) -> bool:
    return _INJECTION.search(text) is not None
