"""Deterministic MIXED-version builder (alternating RU / KK segments under one fixed rule).

Input: aligned RU and KK segment lists (same length, same numbering). Output: MIXED
text plus ``segment_language_map`` (``{"0": "ru", "1": "kk", ...}``, string keys as
the dataset importer expects for ``segment_language_map``).

Rules (fixed by name; record the rule name in ``construction_method``):

* ``alternate_from_ru``: segment 0 RU, 1 KK, 2 RU, ...
* ``alternate_from_kk``: segment 0 KK, 1 RU, 2 KK, ...
* ``headings_kk_body_ru``: heading segments KK, all others RU. A segment is a heading
  iff the RU segment is a single line of at most 100 chars, has letters, and does not
  end with one of ``. ; , :`` (the RU segment decides for both languages).

Segments are copied verbatim from one language, so numeric tokens inside a chosen
segment are never altered. :func:`build_mixed` reports (does not fix) segments whose
numeric tokens differ between RU and KK in ``MixedResult.warnings``.

Limitation: a continuation line that begins like a clause number (e.g. ``3.5 м``)
is parsed as a new clause; both languages are parsed identically, so alignment
still works, but treat such documents with care.
"""

from __future__ import annotations

import re
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict

Lang = Literal["ru", "kk"]
MIXED_RULES: Final = ("alternate_from_ru", "alternate_from_kk", "headings_kk_body_ru")

_CLAUSE: Final = re.compile(r"^[ \t]*(?P<n>\d+(?:\.\d+)*\.?)[ \t]+(?=[^\s\d])")
_ROW_LABEL: Final = re.compile(r"^[ \t|]*(?P<n>\d+(?:\.\d+)*)\.?(?=[\s|]|$)")
_NUM: Final = re.compile(r"\d+(?:[.,]\d+)?")


class AlignmentError(ValueError):
    """RU and KK segments cannot be aligned (count or numbering differs)."""


class Segment(BaseModel):
    model_config = ConfigDict(frozen=True)

    label: str  # normalized number ("1", "1.1", "3.2") or "" (preamble / unnumbered row)
    text: str


class MixedResult(BaseModel):
    rule: str
    text: str
    segment_language_map: dict[str, Lang]
    warnings: list[str]


def split_numbered_clauses(text: str) -> list[Segment]:
    """Split on lines starting with ``1.`` / ``1.1`` / ``3.2.``; continuation lines stay.

    Text before the first clause becomes a segment with label ``""``.
    """
    segs: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        m = _CLAUSE.match(line)
        if m and (m.group("n").endswith(".") or "." in m.group("n")):
            segs.append((m.group("n").rstrip("."), [line]))
        elif segs:
            segs[-1][1].append(line)
        elif line.strip():
            segs.append(("", [line]))
    return [Segment(label=lab, text="\n".join(ls).rstrip()) for lab, ls in segs]


def split_table_rows(text: str) -> list[Segment]:
    """One segment per non-empty line; label = leading row number if present, else ``""``."""
    out: list[Segment] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        m = _ROW_LABEL.match(line)
        out.append(Segment(label=m.group("n") if m else "", text=line.rstrip()))
    return out


def check_alignment(ru: list[Segment], kk: list[Segment]) -> None:
    """Raise :class:`AlignmentError` unless counts and numbering are identical."""
    if len(ru) != len(kk):
        raise AlignmentError(f"segment count differs: ru={len(ru)} kk={len(kk)}")
    for i, (a, b) in enumerate(zip(ru, kk, strict=True)):
        if a.label != b.label:
            raise AlignmentError(f"numbering differs at segment {i}: ru={a.label!r} kk={b.label!r}")


def _body(seg: Segment) -> str:
    return _CLAUSE.sub("", seg.text, count=1) if seg.label else seg.text


def _is_heading(seg: Segment) -> bool:
    body = _body(seg).strip()
    return (
        "\n" not in seg.text.strip()
        and 0 < len(body) <= 100
        and re.search(r"[^\W\d_]", body) is not None
        and body[-1] not in ".;,:"
    )


def _lang_for(rule: str, index: int, ru_seg: Segment) -> Lang:
    if rule == "alternate_from_ru":
        return "ru" if index % 2 == 0 else "kk"
    if rule == "alternate_from_kk":
        return "kk" if index % 2 == 0 else "ru"
    return "kk" if _is_heading(ru_seg) else "ru"


def build_mixed(ru: list[Segment], kk: list[Segment], rule: str) -> MixedResult:
    """Build MIXED text under ``rule``; refuses misaligned input."""
    if rule not in MIXED_RULES:
        raise ValueError(f"unknown rule {rule!r}; expected one of {MIXED_RULES}")
    check_alignment(ru, kk)
    parts: list[str] = []
    lang_map: dict[str, Lang] = {}
    warnings: list[str] = []
    for i, (a, b) in enumerate(zip(ru, kk, strict=True)):
        lang = _lang_for(rule, i, a)
        lang_map[str(i)] = lang
        parts.append((a if lang == "ru" else b).text)
        if _NUM.findall(a.text) != _NUM.findall(b.text):
            warnings.append(f"segment {i}: numeric tokens differ between ru and kk")
    return MixedResult(
        rule=rule, text="\n".join(parts), segment_language_map=lang_map, warnings=warnings
    )
