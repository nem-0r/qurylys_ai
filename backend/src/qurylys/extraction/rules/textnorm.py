"""Contract vocabulary for tolerant matching + page views (see ``core.textnorm``).

The keyword lists mirror the regexes of ``contract.py`` (roles, contract words, amount and
deadline labels, durations, months, legal forms). ``tests/unit/test_textnorm_vocab.py`` checks
that every role word of ``ROLES`` is present, so the two cannot drift apart silently.
"""

# ruff: noqa: RUF001
from __future__ import annotations

from qurylys.core.textnorm import (
    FLAG_FOLDED,
    FLAG_FUZZY,
    Keyword,
    Mode,
    TextView,
    Vocab,
    build_view,
    flag_for,
    fold_key,
    homoglyph_key,
    ocr_key,
)
from qurylys.extraction.rules.normalize import KK_MONTHS, RU_MONTHS
from qurylys.extraction.rules.text import PageText, PageView

__all__ = [
    "CONTRACT_VOCAB",
    "FLAG_FOLDED",
    "FLAG_FUZZY",
    "PageView",
    "flag_for",
    "fold_key",
    "homoglyph_key",
    "ocr_key",
    "page_view",
]

_ROLE_WORDS = (
    "заказчик", "подрядчик", "генподрядчик", "поставщик", "исполнитель",
    "мердігер", "орындаушы", "жеткізуші",
)  # fmt: skip
_CONTRACT_WORDS = ("договор", "шарт", "келісімшарт", "контракт")
_PHRASES = (
    # roles
    ("тапсырыс", "беруші"), ("өнім", "беруші"),
    # supplementary agreement headings
    ("дополнительн", "соглашени"), ("қосымша", "келісім"),
    # amount labels
    ("общая", "стоимость"), ("общая", "сумма"), ("цена", "договора"), ("сумма", "договора"),
    ("стоимость", "работ"), ("стоимость", "договора"), ("жалпы", "құны"), ("жалпы", "сомасы"),
    ("жалпы", "бағасы"), ("шарттың", "сомасы"), ("шарттың", "бағасы"), ("шарттың", "құны"),
    ("шарт", "бағасы"),
    # deadline labels
    ("срок", "выполнения"), ("срок", "завершения"), ("срок", "окончания"),
    ("окончание", "работ"), ("орындау", "мерзімі"), ("аяқтау", "мерзімі"),
    # preamble definitions
    ("деп", "аталатын"), ("в", "дальнейшем"), ("бұдан", "әрі"),
    # durations
    ("жұмыс", "күн"), ("күнтізбелік", "күн"),
    # expanded legal forms
    ("товарищество", "ограниченной", "ответственностью"), ("акционерное", "общество"),
    ("жауапкершілігі", "шектеулі", "серіктестігі"), ("акционерлік", "қоғамы"),
)  # fmt: skip
_DURATION = (("календарн", "number_before"), ("рабоч", "number_before"),
             ("күнтізбелік", "number_before"), ("месяц", "number_before"))  # fmt: skip
_KK_MONTH_STEMS = tuple("қыркүйе" if k == "қыркүйек" else k for k in KK_MONTHS)
# Words the rules use as context to REJECT a candidate (subcontractor roles, legal acts, payment
# terms). When OCR damages them the rejection silently stops working, so they are repairable too.
_CONTEXT_WORDS = (
    "қосалқы", "субподрядчик", "закон", "постановлен", "приказ", "положени", "свидетельств",
    "доверенност", "протокол", "распоряжени", "бұйрық", "қаулы", "хаттама", "сенімхат",
    "куәлік", "кодекс", "правил", "қағида", "оплат", "платеж", "перечисл", "уплат", "аванс",
    "неустойк", "төлем", "гаранти", "кепілдік", "жылғы",
)  # fmt: skip
_FORMS = ("тоо", "ао", "нао", "ип", "ргу", "гу", "кгу", "ргп", "кгп", "гкп", "ккп")

CONTRACT_VOCAB = Vocab(
    [Keyword((w,), "role", "role") for w in _ROLE_WORDS]
    + [Keyword((w,), "contract", "contract") for w in _CONTRACT_WORDS]
    + [Keyword(p, "phrase") for p in _PHRASES]
    + [Keyword((w,), "duration", a) for w, a in _DURATION]
    + [Keyword((w,), "context", "label", fuzzy=len(w) >= 7) for w in _CONTEXT_WORDS]
    + [
        Keyword(("теңге",), "currency", "number_before"),
        Keyword(("тенге",), "currency", "number_before"),
    ]
    + [Keyword(("күн",), "duration", "number_before", suffix=True)]
    + [Keyword((w,), "month", "month") for w in (*RU_MONTHS, *_KK_MONTH_STEMS)]
    + [Keyword((w,), "legal_form", "quote", upper=True) for w in _FORMS]
)


def page_view(page: PageText, mode: Mode) -> PageView | None:
    """Repaired matching view of ``page`` or None when nothing needed repair."""
    view: TextView = build_view(page.text, CONTRACT_VOCAB, mode)
    return PageView(page, view) if view.changed else None
