"""Unit-of-measure normalization (RU/KZ spellings -> canonical code). Pure lookup, no guessing."""

# ruff: noqa: RUF001, RUF002
from __future__ import annotations

import re

from qurylys.core.textnorm import FLAG_FOLDED, fold_key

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
    "м": ("м", "п.м", "пм", "пог.м", "погм", "погонныйметр", "метр", "мп", "метрі"),
    "км": ("км", "километр"),
    "га": ("га", "гектар"),
    "т": ("т", "тн", "тонна", "тонн", "тонна", "тонна."),
    "кг": ("кг", "килограмм"),
    "л": ("л", "литр"),
    "шт": ("шт", "штука", "штук", "дана", "штуки"),
    "усл.шт": ("усл.шт", "условнаяштука", "шартты дана"),
    "компл": ("компл", "комплект", "жиынтық", "жинақ", "к-т", "ккт"),
    "маш.-ч": ("маш.-ч", "машч", "маш.ч", "машина-час", "маш-ч", "маш.-час", "машсағ"),
    "чел.-ч": ("чел.-ч", "челч", "чел.ч", "адам-сағ", "чел-ч", "чел.-час", "адамсағ"),
    "чел.-дн": ("чел.-дн", "чел-дн", "челдн", "адам-күн"),
    "т·км": ("т·км", "ткм", "т.км", "т-км", "т*км", "тоннокилометр", "тонна-километр"),
    "сут": ("сут", "сутки", "день", "күн"),
    "ч": ("ч", "час", "сағ"),
    "рейс": ("рейс",),
    "пара": ("пара", "пар", "жұп"),
    "рулон": ("рулон", "рул"),
    "упак": ("упак", "уп", "упаковка"),
    "кВт·ч": ("квт·ч", "квтч", "квт.ч", "квт/ч", "квт-ч", "квт*ч", "киловатт-час"),
    "услуга": ("услуга", "қызмет"),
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


# The same spellings under ``fold_key`` (Latin look-alikes and Kazakh letters folded). A folded key
# shared by two different codes is dropped: a tolerant reading never picks between units.
_FOLDED: dict[str, str] = {}
_AMBIGUOUS: set[str] = set()
for _k, _v in _LOOKUP.items():
    _fk = fold_key(_k)
    if _FOLDED.setdefault(_fk, _v) != _v:
        _AMBIGUOUS.add(_fk)
for _fk in _AMBIGUOUS:
    del _FOLDED[_fk]


# Estimate pricing bases: "100 м2", "1000 м3", "10 шт" price the work per that many units. The
# base is part of the canonical code ("100 м2") because the quantity is expressed in it; a base
# of 1 is a no-op and drops out ("1 т" -> "т"). Any other number is not a base (never a guess).
UNIT_BASES = frozenset({10, 100, 1000, 10000})
_BASE_PREFIX = re.compile(r"^(\d+)(\D.*)$")
# thousands-of-units spellings of the same bases
_THOUSAND_WORDS = {"тыс": 1000, "мың": 1000}
# Currency words that a split cell can mimic ("т енге" = "тенге"): never read as a unit + overflow.
_NOT_UNITS = frozenset({"тенге", "тг", "руб", "тыс"})
# Compound units that are unambiguous even when the cell carries stray words around them
# ("Работы по чел.-ч", "экипаж 1 чел.-ч").
_DISTINCT = ("чел.-ч", "маш.-ч", "т·км", "чел.-дн")
_WORD = re.compile(r"[^\W\d_]+(?:[-.][^\W\d_]+)*\.?", re.UNICODE)


# Count units of the normative base (ЭСН/РСНБ "1 задвижка", "1 опора", "колодец"): the
# quantity counts these objects, i.e. pieces. Read as "шт" with FLAG_COUNTED; unit_raw keeps
# the printed noun. Nominative singular only: a case form or a plural is not guessed.
FLAG_COUNTED = "unit:counted_object"
_COUNTED_OBJECTS = frozenset(
    {
        "муфта", "задвижка", "клапан", "опора", "фланец", "врезка", "колодец", "насос",
        "шкаф", "фильтр", "вентилятор", "светильник", "решетка", "секция", "стык",
        "отверстие", "люк", "подстанция", "зонт", "дефлектор", "терминал", "иглофильтр",
        "заземлитель", "ковер", "прибор", "агрегат", "тройник", "вентиль", "затвор",
        "компенсатор", "гидрант", "скважина", "трансформатор", "выключатель", "розетка",
        "датчик", "извещатель", "люк-лаз", "заслонка", "горелка", "ячейка", "сорғы", "тірек",
        "құдық",
    }
)  # fmt: skip
# Left out on purpose: nouns that often end a wrapped description line and would then be
# mistaken for a unit ("ввод", "переход", "блок", "узел", "камера", "точка", "отвод", "кран",
# "окно", "дверь").


# "задвижка или клапан": the normative unit names two alternative counted objects.
_ALTERNATIVES = re.compile(r"^\s*([^\W\d_]+)\s+(?:или|немесе)\s+([^\W\d_]+)\s*$", re.UNICODE)


def _counted_object(raw: str) -> str | None:
    alt = _ALTERNATIVES.match(raw.lower().replace("ё", "е"))
    if alt is not None:
        both = alt.group(1) in _COUNTED_OBJECTS and alt.group(2) in _COUNTED_OBJECTS
        return "шт" if both else None
    k = _key(raw)
    m = _BASE_PREFIX.match(k)
    base, noun = (int(m.group(1)), m.group(2)) if m else (1, k)
    if noun not in _COUNTED_OBJECTS:
        return None
    if base == 1:
        return "шт"
    return f"{base} шт" if base in UNIT_BASES else None


def _lookup(raw: str, table: dict[str, str] = _LOOKUP) -> str | None:
    k = _key(raw)
    if not k:
        return None
    return table.get(k) or table.get(k.replace(".", ""))


def _with_base(raw: str, table: dict[str, str] = _LOOKUP) -> str | None:
    k = _key(raw)
    m = _BASE_PREFIX.match(k)
    if m is None:
        return None
    base, rest = (
        int(m.group(1)),
        table.get(m.group(2)) or table.get(m.group(2).replace(".", "")),
    )
    if rest is None or rest == "%":
        return None
    if base == 1:
        return rest
    return f"{base} {rest}" if base in UNIT_BASES else None


def _thousand_units(raw: str) -> str | None:
    k = _key(raw)
    for word in _THOUSAND_WORDS:
        if k.startswith(word):
            rest = _LOOKUP.get(k[len(word) :]) or _LOOKUP.get(k[len(word) :].replace(".", ""))
            if rest and rest != "%":
                return f"1000 {rest}"
    return None


def _overflow(raw: str) -> str | None:
    """A unit followed by words of the neighbouring description cell ("м3 грунта", "т
    конструкций"): the leading part is the unit, the rest is dropped from the code."""
    tokens = raw.split()
    for i in range(len(tokens) - 1, 0, -1):
        rest = tokens[i:]
        if len(rest) > 3 or not all(_WORD.fullmatch(t) for t in rest):
            continue
        if _key("".join(tokens[: i + 1])) in _NOT_UNITS:
            continue
        code = _lookup(" ".join(tokens[:i])) or _with_base(" ".join(tokens[:i]))
        if code is not None and code != "%":
            return code
    return None


def _distinct_compound(raw: str) -> str | None:
    low = raw.lower().replace("ё", "е")
    found = {u for u in _DISTINCT if u in low}
    if len(found) != 1:
        return None
    (unit,) = found
    remainder = low.replace(unit, " ")
    # any other unit token in the cell makes the reading ambiguous ("м3, маш.-ч")
    for tok in re.split(r"[\s,;()]+", remainder):
        if tok.strip(".") and (_lookup(tok) is not None or _with_base(tok) is not None):
            return None
    return unit


def _exact(raw: str) -> str | None:
    return _lookup(raw) or _with_base(raw) or _thousand_units(raw)


def is_exact_unit(raw: str) -> bool:
    """The whole cell is one known unit spelling (with an optional pricing base)."""
    return _exact(raw) is not None


def split_trailing_unit(raw: str) -> tuple[str, str] | None:
    """``"<words> <known unit>"`` -> (words, unit cell), else None.

    A wrapped description that straddles the unit column leaves its last words in front of the
    unit ("РК т", "мм кг", "с м3"). The split is made at the shortest tail that is a known unit
    (optionally followed by description overflow, "м³ грунта"); a pricing base in front of it
    ("100 м2") stays with the unit. Nothing is dropped: ``head + " " + tail`` is the input.
    Never split: a cell that already reads as a unit (``"м3"``, ``"м3 грунта"``), a head made of
    known units only or ending in a unit with a separator (``"м3, маш.-ч"`` holds two units),
    a currency word."""
    tokens = raw.split()
    if len(tokens) < 2 or _exact(raw) or _overflow(raw):
        return None
    for i in range(len(tokens) - 1, 0, -1):
        tail = " ".join(tokens[i:])
        if not (_exact(tail) or _overflow(tail)) or _key(tail) in _NOT_UNITS:
            continue
        while i > 1 and tokens[i - 1].isdigit() and int(tokens[i - 1]) in UNIT_BASES:
            i -= 1  # "100" belongs to "100 м2"
        head = tokens[:i]
        if all(_exact(t) for t in head):
            return None
        if head[-1][-1] in ",;" and _exact(head[-1]):
            return None
        return " ".join(head), " ".join(tokens[i:])
    return None


def normalize_unit(raw: str | None) -> str | None:
    """Canonical unit code (see :func:`normalize_unit_ex`), or None for an unknown spelling."""
    return normalize_unit_ex(raw)[0]


def normalize_unit_ex(raw: str | None) -> tuple[str | None, str | None]:
    """``(code, flag)``: the exact reading first; when it finds nothing, a reading with Latin
    look-alike letters and Kazakh letters folded (``m3`` for ``м3``, ``шaршы м``), flagged
    ``match:folded``. Unknown spellings give ``(None, None)``."""
    code = _normalize_exact(raw)
    if code is not None or raw is None:
        return code, None
    folded = fold_key(raw)
    code = _lookup(folded, _FOLDED) or _with_base(folded, _FOLDED)
    if code is not None and code != "%":
        return code, FLAG_FOLDED
    code = _counted_object(raw)
    if code is not None:
        return code, FLAG_COUNTED
    return None, None


def _normalize_exact(raw: str | None) -> str | None:
    """Canonical unit code, or None when the spelling is unknown (never a guess).

    Accepts the exact spellings in ``_CANON`` (RU and KK), a pricing base in front ("100 м2",
    "1000 м3", "10 шт"; kept in the code), thousands ("тыс. шт" -> "1000 шт"), trailing
    description overflow ("м3 грунта") and stray words around an unambiguous compound unit
    ("Работы по чел.-ч")."""
    if raw is None:
        return None
    return (
        _lookup(raw)
        or _with_base(raw)
        or _thousand_units(raw)
        or _overflow(raw)
        or _distinct_compound(raw)
    )


KNOWN_UNITS = frozenset(_CANON)
