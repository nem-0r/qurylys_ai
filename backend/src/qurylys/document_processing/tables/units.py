"""Unit-of-measure normalization (RU/KZ spellings -> canonical code). Pure lookup, no guessing."""

# ruff: noqa: RUF001
from __future__ import annotations

import re

# Canonical codes are the short Cyrillic forms used in BoQs: м, м2, м3, т, кг, шт, ...
_CANON: dict[str, tuple[str, ...]] = {
    "м3": (
        "м3",
        "м³",
        "куб.м",
        "кубм",
        "куб.метр",
        "кубометр",
        "м.куб",
        "текше метр",
        "текше м",
        "текшем",
        "текше",
    ),
    "м2": (
        "м2",
        "м²",
        "кв.м",
        "квм",
        "кв.метр",
        "квадратныйметр",
        "м.кв",
        "шаршы метр",
        "шаршы м",
        "шаршым",
        "шаршы",
    ),
    "м": ("м", "п.м", "пм", "пог.м", "погм", "погонныйметр", "метр", "мп"),
    "км": ("км", "километр"),
    "т": ("т", "тн", "тонна", "тонн", "тонна"),
    "кг": ("кг", "килограмм"),
    "л": ("л", "литр"),
    "шт": ("шт", "штука", "штук", "дана"),
    "компл": ("компл", "комплект", "жиынтық", "жинақ"),
    "маш.-ч": ("маш.-ч", "машч", "маш.ч", "машина-час"),
    "чел.-ч": ("чел.-ч", "челч", "чел.ч", "адам-сағ"),
    "%": ("%",),
}


def _key(raw: str) -> str:
    s = raw.strip().lower().replace("ё", "е")
    s = re.sub(r"[\s ,;]+", "", s)
    return s.strip(".")


_LOOKUP: dict[str, str] = {}
for _code, _spellings in _CANON.items():
    for _s in _spellings:
        _LOOKUP[_key(_s)] = _code
    _LOOKUP[_key(_code)] = _code
# 'куб.м' loses its dot via _key("куб.м") only at the ends; register the dotted forms stripped.
for _s_key in list(_LOOKUP):
    _LOOKUP.setdefault(_s_key.replace(".", ""), _LOOKUP[_s_key])


def normalize_unit(raw: str | None) -> str | None:
    """Canonical unit code, or None when the spelling is unknown (never a guess)."""
    if raw is None:
        return None
    k = _key(raw)
    if not k:
        return None
    return _LOOKUP.get(k) or _LOOKUP.get(k.replace(".", ""))


KNOWN_UNITS = frozenset(_CANON)
