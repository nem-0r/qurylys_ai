"""Deterministic tolerant keyword matching for RU/KK text (pure; no models, no I/O).

Rules in this code base match keywords with exact regexes. Real documents break exact matching in
predictable ways: Kazakh letters typed with Russian ones (``берушы`` for ``беруші``), Latin
look-alikes inside Cyrillic words (``ТОО`` typed with Latin ``T``/``O``), OCR confusions
(``З`` read as ``3``), hyphenated line breaks (``Подряд-⏎чик``) and letter-spaced headers
(``И т о г о``). This module repairs those variants *for matching only*:

* ``build_view`` returns a :class:`TextView`: a copy of the text in which damaged keywords are
  replaced by their canonical spelling, plus an offset map back to the original. Callers run
  their exact rules on the view and read values and evidence from the ORIGINAL text through the
  map; stored raw values are never altered.
* Matching is layered and exact always wins: ``exact`` (no change) < ``folded`` (Unicode NFKC,
  case-fold, Kazakh-letter folding, Latin-to-Cyrillic homoglyph folding, hyphen joins,
  letter-spaced words) < ``fuzzy`` (OCR confusions and edit distance <= 1, keywords of 6+ letters
  only, and only with an explicit context anchor or a second keyword of a phrase next to it).
* Every repair is reported so callers can record ``match:folded`` / ``match:fuzzy`` flags.
"""

# ruff: noqa: RUF001, RUF002, RUF003
from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Final, Literal

Mode = Literal["folded", "fuzzy"]
FLAG_FOLDED: Final = "match:folded"
FLAG_FUZZY: Final = "match:fuzzy"
MIN_FUZZY_LEN: Final = 5  # keywords shorter than this never match by edit distance
MAX_SUFFIX: Final = 10  # case endings / possessives after a keyword stem
MAX_SHORT_SUFFIX: Final = 2  # same, for fuzzy matches of stems under 8 letters

# Kazakh letters folded to their Russian base. Used for MATCHING ONLY.
_KZ_FOLD = {
    "ә": "а", "ғ": "г", "қ": "к", "ң": "н", "ө": "о", "ұ": "у", "ү": "у", "һ": "х", "і": "и",
    "ё": "е", "ы": "и",
}  # fmt: skip
# Latin letters (lower case, applied after case-folding) that look like Cyrillic ones.
_HOMOGLYPH = {
    "a": "а", "b": "в", "c": "с", "e": "е", "h": "н", "i": "и", "k": "к", "m": "м", "o": "о",
    "p": "р", "t": "т", "x": "х", "y": "у",
}  # fmt: skip
# OCR confusions between digits / look-alike letters and Cyrillic letters (fuzzy mode only).
_OCR_FOLD = {"0": "о", "3": "з", "6": "б", "1": "и", "l": "и", "|": "и", "!": "и", "©": "о"}
_FOLD_TABLE = str.maketrans({**_KZ_FOLD, **_HOMOGLYPH})
_OCR_TABLE = str.maketrans(_OCR_FOLD)
_HOMOGLYPH_TABLE = str.maketrans(_HOMOGLYPH)


@lru_cache(maxsize=4096)
def _norm_char(ch: str) -> str:
    n = unicodedata.normalize("NFKC", ch).casefold()
    return n if len(n) == 1 else ch.lower() if len(ch.lower()) == 1 else ch


def _norm(text: str) -> str:
    return "".join(_norm_char(c) for c in text)


def fold_key(text: str) -> str:
    """Matching key: NFKC + case-fold + Kazakh-letter fold + Latin-to-Cyrillic fold. Always the
    same length as ``text`` (a character whose normal form has another length is kept)."""
    return _norm(text).translate(_FOLD_TABLE)


def homoglyph_key(text: str) -> str:
    """Like :func:`fold_key` but only Latin look-alikes are folded (Kazakh letters stay)."""
    return _norm(text).translate(_HOMOGLYPH_TABLE)


def ocr_key(text: str) -> str:
    """:func:`fold_key` plus OCR digit/letter confusions (0 o, 3 з, 6 б, 1 l | и)."""
    return _norm(text).translate(_OCR_TABLE).translate(_FOLD_TABLE)


def fold_text(text: str) -> str:
    """Length-preserving matching form of a whole string."""
    return fold_key(text)


# ------------------------------------------------------------------------------ vocabulary


Anchor = Callable[[str, int, int], bool]


@dataclass(frozen=True)
class Keyword:
    """A canonical keyword (or phrase) and how it may be recovered.

    ``words`` are canonical lower-case words; a phrase needs all of them in a row, which anchors
    the match by itself. A single word may be matched by edit distance only when ``anchor`` names
    a context check (see :data:`ANCHORS`) and it has 6+ letters. ``upper`` keywords (legal-form
    abbreviations) are matched by Latin look-alike folding only and restored in upper case."""

    words: tuple[str, ...]
    group: str
    anchor: str | None = None
    upper: bool = False
    fuzzy: bool = True  # False for truncated stems ("нормативн"): a prefix is not OCR damage
    suffix: bool | None = None  # case ending allowed; default: words of 4+ letters, not ``upper``


def _always(_t: str, _s: int, _e: int) -> bool:
    return True


# Structural anchors. They look at the ORIGINAL line around the token: the keyword must stand in
# the construct the rule itself requires (a label followed by a colon, a quoted role, a month
# between a day and a year, a duration next to a number ...).
_ROLE_BEFORE = re.compile(r"(?:[«\"“„]|именуем\w*[^\n]{0,30}?в\s+дальнейшем\s*[«\"“„]?)\s*$", re.I)
_ROLE_AFTER = re.compile(r"^[ \t]*(?:[:\-–—»\"”]|\()", re.I)
_CONTRACT_AFTER = re.compile(
    r"^[^\n]{0,80}?(?:№|N[oо°]\.?\s*\d|\d{1,2}\.\d{1,2}\.\d{4}|\d{4}\s*ж|\bот\b|далее|бұдан\s+әрі"
    r"|заключ|жасас|қол\s*қой)",
    re.I,
)
_CONTRACT_BEFORE = re.compile(r"(?:настоящ\w*|осы|данн\w*|к|по|в)\s+$", re.I)
_LABEL_AFTER = re.compile(r"^[^\n]{0,60}?(?:\d|[:\-–—])", re.I)
_MONTH_BEFORE = re.compile(
    r"\d{1,2}\s*[»\"”]?\s*$|\d{4}\s*(?:жылғы|жылдың|жылы|ж\.)\s*[«\"“]?\d{0,2}\s*[»\"”]?\s*$"
)
_MONTH_AFTER = re.compile(r"^\w{0,6}\s*\d{4}")
_NUM_BEFORE = re.compile(r"\d\s*(?:\([^)\n]{0,60}\)\s*)?$")
_QUOTE_NEAR = re.compile(r"[«\"“”»]")
_AMOUNT_AFTER = re.compile(r"^[^\n]{0,50}?\d")


def _line_before(text: str, s: int, width: int = 160) -> str:
    return text[max(text.rfind("\n", 0, s) + 1, s - width, 0) : s]


def _line_after(text: str, e: int, width: int = 160) -> str:
    nl = text.find("\n", e)
    return text[e : min(len(text) if nl < 0 else nl, e + width)]


def _anchor_role(t: str, s: int, e: int) -> bool:
    return bool(_ROLE_BEFORE.search(_line_before(t, s)) or _ROLE_AFTER.match(_line_after(t, e)))


def _anchor_contract(t: str, s: int, e: int) -> bool:
    return bool(
        _CONTRACT_AFTER.match(_line_after(t, e)) or _CONTRACT_BEFORE.search(_line_before(t, s))
    )


def _anchor_label(t: str, s: int, e: int) -> bool:
    return bool(_LABEL_AFTER.match(_line_after(t, e)))


def _anchor_month(t: str, s: int, e: int) -> bool:
    return bool(_MONTH_BEFORE.search(_line_before(t, s)) or _MONTH_AFTER.match(_line_after(t, e)))


def _anchor_number_before(t: str, s: int, e: int) -> bool:
    # a PDF line break may separate the number from its unit ("90 (девяносто)⏎календарных")
    return bool(_NUM_BEFORE.search(t[max(0, s - 100) : s]))


def _anchor_quote(t: str, s: int, e: int) -> bool:
    before = _line_before(t, s, 60)
    after = _line_after(t, e, 60)
    return bool(_QUOTE_NEAR.search(before[-4:]) or _QUOTE_NEAR.search(after[:60]))


def _anchor_amount(t: str, s: int, e: int) -> bool:
    return bool(_AMOUNT_AFTER.match(_line_after(t, e)))


def _anchor_line_start(t: str, s: int, e: int) -> bool:
    return len(t[:s].split()) <= 2


ANCHORS: dict[str, Anchor] = {
    "line_start": _anchor_line_start,
    "role": _anchor_role,
    "contract": _anchor_contract,
    "label": _anchor_label,
    "month": _anchor_month,
    "number_before": _anchor_number_before,
    "quote": _anchor_quote,
    "amount": _anchor_amount,
    # Table headers: the anchor is the table itself (a header row needs 3+ distinct roles).
    "table_header": _always,
}


@dataclass(frozen=True)
class _Cand:
    """One way a token can read as a vocabulary word."""

    word: str
    level: int  # 0 exact, 1 folded, 2 fuzzy
    prefix_len: int  # original characters replaced by the canonical word


@dataclass(frozen=True)
class Repair:
    start: int  # in the INPUT text
    end: int
    replacement: str
    level: Mode
    group: str


class Vocab:
    """Compiled keyword set. Build once per vocabulary (module level)."""

    def __init__(self, keywords: Iterable[Keyword]) -> None:
        self.keywords: tuple[Keyword, ...] = tuple(keywords)
        self.words: dict[str, list[Keyword]] = {}
        for kw in self.keywords:
            for w in kw.words:
                self.words.setdefault(w, []).append(kw)
        self._folded: dict[str, list[str]] = {}
        self._homo: dict[str, list[str]] = {}
        self._fuzzy: dict[str, list[str]] = {}
        for w in self.words:
            self._folded.setdefault(fold_key(w), []).append(w)
            self._homo.setdefault(homoglyph_key(w), []).append(w)
            if len(w) >= MIN_FUZZY_LEN and any(k.fuzzy for k in self.words[w]):
                for v in _variants(ocr_key(w)):
                    self._fuzzy.setdefault(v, []).append(w)
        self._suffix: dict[str, bool] = {
            w: any(k.suffix if k.suffix is not None else len(w) >= 4 and not k.upper for k in kws)
            for w, kws in self.words.items()
        }
        self._lengths = sorted({len(w) for w in self.words})
        self._fuzzy_lengths = sorted({len(w) for w in self.words if len(w) >= MIN_FUZZY_LEN})
        self._cache: dict[str, tuple[_Cand, ...]] = {}

    def _only_upper(self, word: str) -> bool:
        return all(k.upper for k in self.words[word])

    def candidates(self, token: str, max_level: int) -> tuple[_Cand, ...]:
        key = f"{max_level}:{token}"
        hit = self._cache.get(key)
        if hit is None:
            hit = self._cands(token, max_level)
            if len(self._cache) < 200_000:
                self._cache[key] = hit
        return hit

    def _cands(self, token: str, max_level: int) -> tuple[_Cand, ...]:
        low = token.lower()
        out: dict[str, _Cand] = {}
        for L in self._lengths:
            if len(low) < L:
                continue
            for w in self._exact_words(low, L):
                if len(low) == L or self._suffix[w]:
                    out[w] = _Cand(w, 0, L)
        for L in self._lengths:
            if len(token) < L or len(token) - L > MAX_SUFFIX:
                continue
            pre = token[:L]
            for w in self._homo.get(homoglyph_key(pre), ()):
                if len(token) > L and not self._suffix[w]:
                    continue
                if self._only_upper(w) and not (len(token) == L and _is_upperish(token)):
                    continue
                out.setdefault(w, _Cand(w, 1, L))
            for w in self._folded.get(fold_key(pre), ()):
                if not self._only_upper(w) and (len(token) == L or self._suffix[w]):
                    out.setdefault(w, _Cand(w, 1, L))
        if max_level >= 2 and len(token) >= MIN_FUZZY_LEN - 1:
            best: dict[str, tuple[int, int, int]] = {}  # word -> (distance, |m-L|, original len)
            for ln, back in _ocr_forms(token):
                for L in self._fuzzy_lengths:
                    for m in (L, L + 1, L - 1):
                        if m < 1 or m > len(ln):
                            continue
                        orig_len = back[m - 1]
                        # a short stem plus a long ending is another word ("единичной" is not
                        # "единиц"): edit distance only with a case ending of at most 2 letters
                        if len(token) - orig_len > (MAX_SUFFIX if L >= 8 else MAX_SHORT_SUFFIX):
                            continue
                        pre = ln[:m]
                        for v in _variants(pre):
                            for w in self._fuzzy.get(v, ()):
                                if len(w) != L:
                                    continue
                                key = ocr_key(w)
                                if _within_one(pre, key):
                                    cand = (0 if pre == key else 1, abs(m - L), orig_len)
                                    if w not in best or cand < best[w]:
                                        best[w] = cand
            for w, (_, _, orig_len) in best.items():
                out.setdefault(w, _Cand(w, 2, orig_len))
        return tuple(out.values())

    def _exact_words(self, low: str, L: int) -> list[str]:
        w = low[:L]
        return [w] if w in self.words else []


def _is_upperish(token: str) -> bool:
    letters = [c for c in token if c.isalpha()]
    return bool(letters) and all(c.isupper() for c in letters)


def _variants(s: str) -> set[str]:
    return {s} | {s[:i] + s[i + 1 :] for i in range(len(s))}


def _within_one(a: str, b: str) -> bool:
    """Levenshtein distance <= 1."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        return sum(1 for x, y in zip(a, b, strict=True) if x != y) == 1
    if la > lb:
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1 :]


def _ocr_forms(token: str) -> list[tuple[str, list[int]]]:
    """OCR keys of ``token`` with a map from key length to original length. A second form reads
    Latin ``rn`` as ``м``. Tokens that are mostly digits are not words and yield nothing."""
    letters = sum(1 for c in token if c.isalpha())
    if letters * 2 < len(token):
        return []
    forms: list[tuple[str, list[int]]] = []
    key = ocr_key(token)
    forms.append((key, list(range(1, len(token) + 1))))
    low = token.lower()
    if "rn" in low:
        chars: list[str] = []
        back: list[int] = []
        i = 0
        while i < len(token):
            if low.startswith("rn", i):
                chars.append("м")
                i += 2
            else:
                chars.append(key[i])
                i += 1
            back.append(i)
        forms.append(("".join(chars), back))
    return forms


# ------------------------------------------------------------------------------ edits & views


@dataclass(frozen=True)
class TextView:
    """Matching copy of a text with an offset map back to the original.

    ``lo[j]``/``hi[j]`` give the original character range that produced view character ``j``."""

    source: str
    text: str
    lo: tuple[int, ...] = field(repr=False)
    hi: tuple[int, ...] = field(repr=False)
    repairs: tuple[Repair, ...] = ()

    @property
    def changed(self) -> bool:
        return self.text != self.source

    def original_range(self, start: int, end: int) -> tuple[int, int]:
        """Original range covering view range ``[start, end)``."""
        if end <= start:
            p = self.lo[start] if start < len(self.lo) else len(self.source)
            return p, p
        return self.lo[start], self.hi[end - 1]

    def original_text(self, start: int, end: int) -> str:
        a, b = self.original_range(start, end)
        return self.source[a:b]

    @property
    def levels(self) -> frozenset[str]:
        return frozenset(r.level for r in self.repairs)


def identity_view(text: str) -> TextView:
    return TextView(text, text, tuple(range(len(text))), tuple(range(1, len(text) + 1)))


def _apply(view: TextView, edits: Sequence[Repair]) -> TextView:
    """Apply non-overlapping edits (positions in ``view.text``) and compose the offset maps."""
    if not edits:
        return view
    parts: list[str] = []
    lo: list[int] = []
    hi: list[int] = []
    pos = 0
    text = view.text
    for ed in sorted(edits, key=lambda r: r.start):
        parts.append(text[pos : ed.start])
        lo.extend(view.lo[pos : ed.start])
        hi.extend(view.hi[pos : ed.start])
        parts.append(ed.replacement)
        if ed.replacement:
            a = view.lo[ed.start] if ed.start < len(view.lo) else len(view.source)
            b = view.hi[ed.end - 1] if ed.end > ed.start else a
            lo.extend([a] * len(ed.replacement))
            hi.extend([max(b, a)] * len(ed.replacement))
        pos = ed.end
    parts.append(text[pos:])
    lo.extend(view.lo[pos:])
    hi.extend(view.hi[pos:])
    return TextView(view.source, "".join(parts), tuple(lo), tuple(hi), view.repairs + tuple(edits))


_HYPHEN_BREAK = re.compile(r"(?<=[^\W\d_])[-\u00ad][ \t]*\n[ \t]*(?=[a-zа-яёәіңғүұқөһ])")
# >= 4 single letters separated by single spaces ("И т о г о"): a letter-spaced word.
_SPACED = re.compile(r"(?<![^\W\d_])(?:[^\W\d_][  ]){3,}[^\W\d_](?![^\W\d_])")
# OCR reads Kazakh і / ө as "!" / "©" inside a word; those marks stay part of the token
_TOKEN = re.compile(r"(?<![^\W_])[^\W_]+(?:[!©|][^\W_]+)*[!©|]?(?![^\W_])")


def structural_edits(text: str) -> list[Repair]:
    """Hyphenated line breaks and letter-spaced words, as edits on ``text``."""
    out = [Repair(m.start(), m.end(), "", "folded", "join") for m in _HYPHEN_BREAK.finditer(text)]
    for m in _SPACED.finditer(text):
        out.append(Repair(m.start(), m.end(), re.sub(r"[  ]", "", m.group(0)), "folded", "spaced"))
    return out


def _case_like(original: str, canonical: str) -> str:
    letters = [c for c in original if c.isalpha()]
    if len(letters) >= 2 and all(c.isupper() for c in letters):
        return canonical.upper()
    if original[:1].isupper():
        return canonical[:1].upper() + canonical[1:]
    return canonical


@dataclass(frozen=True)
class _Tok:
    start: int
    end: int
    text: str


def _phrase_ok(vocab: Vocab, toks: Sequence[_Tok], i: int, kw: Keyword, view: str, level: int,
               picks: dict[int, _Cand]) -> bool:  # fmt: skip
    """All words of phrase ``kw`` start at token ``i`` (separated by blanks only)."""
    for k, w in enumerate(kw.words):
        j = i + k
        if j >= len(toks):
            return False
        if k and view[toks[j - 1].end : toks[j].start].strip(" \t\n "):
            return False
        cands = vocab.candidates(toks[j].text, level)
        if not any(c.word == w for c in cands):
            return False
    return True


def repair_tokens(text: str, vocab: Vocab, mode: Mode) -> list[Repair]:
    """Token repairs on ``text`` for ``mode`` (``fuzzy`` includes ``folded``)."""
    level = 2 if mode == "fuzzy" else 1
    toks = [_Tok(m.start(), m.end(), m.group(0)) for m in _TOKEN.finditer(text)]
    repairs: dict[int, Repair] = {}
    for i, tok in enumerate(toks):
        cands = vocab.candidates(tok.text, level)
        exact_len = max((c.prefix_len for c in cands if c.level == 0), default=0)
        # an exact reading stands unless a tolerant one explains MORE of the token
        # ("күнтізбел1к" starts with the exact "күн" but is a damaged "күнтізбелік")
        cands = tuple(c for c in cands if c.level > 0 and c.prefix_len > exact_len)
        if not cands:
            continue
        best: tuple[int, _Cand, Keyword] | None = None
        for c in sorted(cands, key=lambda c: (c.level, -len(c.word))):
            for kw in vocab.words[c.word]:
                if _accept(vocab, toks, i, kw, c, text, level):
                    best = (c.level, c, kw)
                    break
            if best:
                break
        if best is None:
            continue
        lv, c, kw = best
        original = tok.text[: c.prefix_len]
        canon = c.word.upper() if kw.upper else _case_like(original, c.word)
        if canon == original:
            continue
        repairs[i] = Repair(tok.start, tok.start + c.prefix_len, canon,
                            "fuzzy" if lv == 2 else "folded", kw.group)  # fmt: skip
    # a phrase partner that is exact is fine; partners that are damaged are repaired together
    return list(repairs.values())


def _accept(vocab: Vocab, toks: Sequence[_Tok], i: int, kw: Keyword, c: _Cand, text: str,
            level: int) -> bool:  # fmt: skip
    tok = toks[i]
    start, end = tok.start, tok.start + c.prefix_len
    if len(kw.words) > 1:
        k = kw.words.index(c.word)
        return _phrase_ok(vocab, toks, i - k, kw, text, level, {}) if i - k >= 0 else False
    anchor = ANCHORS.get(kw.anchor) if kw.anchor else None
    if c.level == 2:  # edit distance: explicit anchor required
        return anchor is not None and anchor(text, start, end)
    if kw.upper:  # abbreviations: look-alike letters only inside the construct
        return anchor is None or anchor(text, start, end)
    if len(c.word) < MIN_FUZZY_LEN and anchor is not None:
        return anchor(text, start, end)
    return True


def build_view(text: str, vocab: Vocab, mode: Mode) -> TextView:
    """Matching view of ``text``: joins, letter-spaced words, then keyword repairs."""
    view = identity_view(text)
    view = _apply(view, _non_overlapping(structural_edits(text)))
    return _apply(view, repair_tokens(view.text, vocab, mode))


def _non_overlapping(edits: list[Repair]) -> list[Repair]:
    out: list[Repair] = []
    last = -1
    for ed in sorted(edits, key=lambda r: (r.start, r.end)):
        if ed.start >= last:
            out.append(ed)
            last = max(last, ed.end)
    return out


def flag_for(levels: Iterable[str]) -> str | None:
    """``match:fuzzy`` when any repair was an edit-distance one, else ``match:folded``."""
    ls = set(levels)
    if "fuzzy" in ls:
        return FLAG_FUZZY
    if ls:
        return FLAG_FOLDED
    return None


def repair_string(text: str, vocab: Vocab, mode: Mode) -> tuple[str, str | None]:
    """Repaired copy of a short string (a table header cell) and the match flag, if any."""
    view = build_view(text, vocab, mode)
    return view.text, flag_for(r.level for r in view.repairs)
