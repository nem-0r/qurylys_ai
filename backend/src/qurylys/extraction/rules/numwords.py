"""Deterministic parser of Russian and Kazakh number words (``три миллиона ... пятьсот``).

Used only to cross-check the digits of an amount against the amount in words printed next to
it. Pure and conservative: any word it does not know makes the whole phrase unparseable
(``None``); nothing is guessed. Numbers are integers; the fractional part (``50 тиын``) is
ignored. Matching is on the folded key (Kazakh letters and Latin look-alikes folded)."""

# ruff: noqa: RUF001
from __future__ import annotations

import re

from qurylys.core.textnorm import fold_key

# (stem, value) longest stems first; a word is its stem plus any case ending.
_RU_STEMS = (
    ("одиннадцат", 11), ("двенадцат", 12), ("тринадцат", 13), ("четырнадцат", 14),
    ("пятнадцат", 15), ("шестнадцат", 16), ("семнадцат", 17), ("восемнадцат", 18),
    ("девятнадцат", 19), ("двадцат", 20), ("тридцат", 30), ("сорок", 40),
    ("пятьдесят", 50), ("пятидесят", 50), ("шестьдесят", 60), ("шестидесят", 60),
    ("семьдесят", 70), ("семидесят", 70), ("восемьдесят", 80), ("восьмидесят", 80),
    ("девяносто", 90), ("девяност", 90),
    ("двести", 200), ("двухсот", 200), ("триста", 300), ("трехсот", 300), ("четыреста", 400),
    ("четырехсот", 400), ("пятьсот", 500), ("пятисот", 500), ("шестьсот", 600),
    ("шестисот", 600), ("семьсот", 700), ("семисот", 700), ("восемьсот", 800),
    ("восьмисот", 800), ("девятьсот", 900), ("девятисот", 900),
    ("десят", 10), ("одн", 1), ("один", 1), ("двух", 2), ("две", 2), ("два", 2),
    ("трех", 3), ("три", 3), ("четыр", 4), ("пят", 5), ("шест", 6), ("сем", 7),
    ("восем", 8), ("восьм", 8), ("девят", 9), ("сто", 100), ("ста", 100),
)  # fmt: skip
_KK_WORDS = {
    "бір": 1, "екі": 2, "үш": 3, "төрт": 4, "бес": 5, "алты": 6, "жеті": 7, "сегіз": 8,
    "тоғыз": 9, "он": 10, "жиырма": 20, "отыз": 30, "қырық": 40, "елу": 50, "алпыс": 60,
    "жетпіс": 70, "сексен": 80, "тоқсан": 90, "жүз": 100,
}  # fmt: skip
_SCALES = (("тысяч", 10**3), ("мың", 10**3), ("миллиард", 10**9), ("миллион", 10**6))
_STOP = ("тенге", "теңге", "руб", "доллар", "евро", "тг", "тиын", "копе", "нол", "нөл", "usd")
_RU = tuple((fold_key(s), v) for s, v in _RU_STEMS)
_KK = {fold_key(w): v for w, v in _KK_WORDS.items()}
_KK_SCALES = tuple((fold_key(s), v) for s, v in _SCALES)
_TOKEN = re.compile(r"[^\W\d_]+")


def _small(key: str) -> int | None:
    if key in _KK:
        return _KK[key]
    for stem, value in _RU:
        if key.startswith(stem):
            return value
    return None


def words_to_int(text: str) -> int | None:
    """Value of the number words in ``text`` up to the first currency word, else None."""
    total = current = 0
    seen = False
    for m in _TOKEN.finditer(text):
        key = fold_key(m.group(0))
        if key.startswith(tuple(fold_key(s) for s in _STOP)):
            break
        if key in ("и", "ше", "жане"):
            continue
        if key == "жуз":  # Kazakh hundreds follow the multiplier: екі жүз = 200
            current = (current or 1) * 100
            seen = True
            continue
        scale = next((v for s, v in _KK_SCALES if key.startswith(s)), None)
        if scale is not None:
            total += (current or 1) * scale
            current = 0
            seen = True
            continue
        small = _small(key)
        if small is None:
            return None
        current += small
        seen = True
    return total + current if seen else None
