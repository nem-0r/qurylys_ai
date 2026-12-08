"""Computed dataset invariants (RESEARCH_DESIGN 5.1, D1 QA list). Pure functions, no DB.

These replace reliance on the human-set ``invariants_passed`` flag for RD 5.1 invariants 2 and
4 (the flag is kept as an additional human attestation):

(a) ``source_document_issues``: final excerpts come from distinct source documents
    (``source_doc_group`` unique, non-null ``source_file_sha256`` unique).
(b) ``numeric_token_issues``: all six condition texts carry the same numeric tokens and unit
    powers as RU_STANDARD (dates, amounts, quantities, codes). Rules:

    - A token is a maximal run of ASCII digits joined by ``.``/``,``; ``,`` -> ``.``.
    - Thousands separators are removed first: a 1-3 digit group followed by groups of exactly
      three digits, each after ONE space / NBSP / thin space (``1 250 000,00`` ==
      ``1250000,00``). Two separate numbers that happen to look like that (``п. 2 100``) are
      joined too; if word order then differs between texts this is reported (a false alarm a
      reviewer resolves), never silently passed.
    - Dates are one token with their separators and leading zeros: ``01.02.2025`` ->
      ``01.02.2025``; ``01,02,2025`` is the same token; ``1.02.2025`` or ``2025-02-01`` is a
      different token (a reformatted date is a violation, as intended).
    - A trailing ``2``/``3`` right after a known length-unit stem (``м``, ``см``, ``мм``,
      ``км``, ``m``, ``cm``, ``mm``, ``km``, optionally followed by ``.``; the stem must not be
      the end of a longer word) is a unit POWER, not a number. Letters that are not unit
      stems keep their digits as numbers: a Cyrillic concrete/rebar grade line "Es-2 concrete
      Ve-25, class A-3" (written without hyphens) -> ``2``, ``25``, ``3``.
    - Unit powers are a separate sequence of ``^2``/``^3``: ``м2``, ``м²``, ``кв. м`` and
      ``шаршы метр`` are all ``^2`` (``куб.``/``текше`` ``^3``), so glossary unit substitution
      ``м3`` -> ``куб. м`` passes while ``м3`` -> ``м2`` is caught.
    - Across languages the MULTISETS are compared (KZ word order differs); a VARIANT and the
      STANDARD of the same language are also compared as ORDERED sequences (swaps are caught).
(d) ``substitution_issues``: a VARIANT text differs from its STANDARD only inside the spans of
    its ``substitution_log`` (checked only when a log is present).
    ``strict_substitution_issues`` (profiles with ``substitution_spans_only == "error"``, i.e.
    thesis_v1): every entry carries ``standard_surface`` and ``variant_surface``, both slices
    equal them, the pair matches a non-rejected glossary term of the variant's language (see
    ``form_matches``) and the text outside the spans is identical. A missing log on a VARIANT
    that differs from its STANDARD is an error there (dataset.validate_dataset).
(e) ``glossary_term_issues``: every accepted glossary term has a non-empty attestation and
    validity ratings ``valid_a`` and ``valid_b`` both true.
(f) ``glossary_normaliser_issues`` (protocol A6/A7): glossary terms whose concept is a VALUE
    of a scored field (category ``unit`` -> field ``unit``, plus an explicit ``value_fields``
    mapping) are run through the frozen normaliser; approved equivalents that normalise apart
    (split), different concepts that normalise together (merge), forms that normalise to
    nothing, and date/deadline forms the normaliser cannot parse are reported.

``substitution_log`` entry format (one object per substituted span, offsets into the VARIANT
text, end exclusive)::

    {"variant_start": 10, "variant_end": 27,          # or "start"/"end", "char_start"/"char_end"
     "variant_surface": "Исполнитель работ",          # required under thesis_v1; = the slice
     "surface": "Исполнитель работ",                  # optional alias; must equal the slice
     "standard_surface": "Подрядчик",                 # required under thesis_v1
     "standard_start": 10,                            # optional; must equal the computed offset
     "concept_key": "contractor_role", "lemma": "..."}  # optional, informational

Invariant (c) (every gold value grounded in every condition text) stays in
``research.gold.invariant_issues``.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from qurylys.evaluation.normalize import FIELD_KINDS, normalize, parse_status

REFERENCE_CONDITION = "RU_STANDARD"
VARIANT_OF: Mapping[str, str] = {
    "RU_VARIANT": "RU_STANDARD",
    "KZ_VARIANT": "KZ_STANDARD",
    "MIXED_VARIANT": "MIXED_STANDARD",
}

_NUMBER = re.compile(r"(?<![0-9])[0-9]+(?:[.,][0-9]+)*")
# Thousands grouping: a 1-3 digit group followed by groups of EXACTLY three digits, each
# separated by one space / NBSP / thin space / narrow NBSP ("1 250 000,00" -> "1250000,00").
_THOUSANDS = re.compile(r"(?<![0-9.,])([0-9]{1,3})((?:[ \u00a0\u2009\u202f][0-9]{3})+)(?![0-9])")
_GROUP_SEP = re.compile(r"[ \u00a0\u2009\u202f]")
# Known length-unit stems that may carry a power (m2, km3, "м.2"); a letter right before the
# stem means it is part of another word; "кв.м2" is a unit (the dot is not a letter).
_UNIT_STEM = r"(?<![^\W\d_])(?:м|см|мм|км|m|cm|mm|km)\.?"
_UNIT_BEFORE_DIGIT = re.compile(_UNIT_STEM + r"\Z", re.IGNORECASE)
_UNIT_SUPERSCRIPT = re.compile(_UNIT_STEM + r"([²³])", re.IGNORECASE)
_UNIT_WORD = re.compile(
    r"(?<![^\W\d_])(кв|куб|квадратн\w*|кубическ\w*|шаршы|текше)\.?\s*"
    r"(?:м|см|мм|км|метр\w*)(?![^\W\d_])(?!\.?[23²³](?![0-9]))",  # "кв.м2": counted once
    re.IGNORECASE,
)
_WORD_POWER = {"кв": "2", "квадратн": "2", "шаршы": "2", "куб": "3", "кубическ": "3", "текше": "3"}
_OFFSET_KEYS: tuple[tuple[str, str], ...] = (
    ("variant_start", "variant_end"),
    ("start", "end"),
    ("char_start", "char_end"),
)
_STANDARD_KEYS = ("standard_surface", "original", "standard")


def join_thousands(text: str) -> str:
    """Remove thousands separators inside digit groups (see ``_THOUSANDS``)."""
    return _THOUSANDS.sub(lambda m: m.group(1) + _GROUP_SEP.sub("", m.group(2)), text)


def _is_unit_power(text: str, token: str, start: int) -> bool:
    # pos/endpos (not slicing): the lookbehind still sees the character before the stem
    return token in ("2", "3") and bool(_UNIT_BEFORE_DIGIT.search(text, max(0, start - 4), start))


def numeric_sequence(text: str) -> list[str]:
    """Numeric tokens of a text IN ORDER (see the module docstring for the rules)."""
    text = join_thousands(text)
    out: list[str] = []
    for m in _NUMBER.finditer(text):
        token = m.group(0)
        start = m.start()
        if _is_unit_power(text, token, start):
            continue  # unit power (м2, km3): counted by unit_powers(), not as a number
        out.append(token.replace(",", "."))
    return out


def numeric_tokens(text: str) -> Counter[str]:
    """Multiset of normalised numeric tokens of a text (see module docstring)."""
    return Counter(numeric_sequence(text))


def unit_powers(text: str) -> list[str]:
    """Unit powers in text order as ``"^2"``/``"^3"``: ``м2``/``м³``/``кв. м``/``шаршы метр``
    are all ``^2``, so a glossary unit substitution (``м3`` -> ``куб. м``) keeps the sequence
    while ``м3`` -> ``м2`` changes it."""
    text = join_thousands(text)
    events: list[tuple[int, str]] = []
    for m in _NUMBER.finditer(text):
        token = m.group(0)
        start = m.start()
        if _is_unit_power(text, token, start):
            events.append((start, "^" + token))
    for m in _UNIT_SUPERSCRIPT.finditer(text):
        events.append((m.start(1), "^2" if m.group(1) == "²" else "^3"))
    for m in _UNIT_WORD.finditer(text):
        word = m.group(1).casefold()
        power = next(v for k, v in _WORD_POWER.items() if word.startswith(k))
        events.append((m.start(), "^" + power))
    return [p for _, p in sorted(events)]


def _diff(ref: Counter[str], got: Counter[str]) -> str:
    missing = sorted((ref - got).elements())
    extra = sorted((got - ref).elements())
    parts = []
    if missing:
        parts.append(f"missing {missing[:8]}{' ...' if len(missing) > 8 else ''}")
    if extra:
        parts.append(f"extra {extra[:8]}{' ...' if len(extra) > 8 else ''}")
    return "; ".join(parts)


def _order_diff(ref: Sequence[str], got: Sequence[str]) -> str:
    i = next((k for k, (a, b) in enumerate(zip(ref, got, strict=False)) if a != b), 0)
    return f"first difference at position {i}: {ref[i]!r} vs {got[i]!r}"


def numeric_token_issues(
    texts: Mapping[str, str], reference: str = REFERENCE_CONDITION
) -> list[str]:
    """Messages for condition texts whose numeric tokens or unit powers differ.

    Across languages (every condition vs ``reference``) the MULTISETS must be equal (word
    order differs between RU and KZ). A VARIANT and its STANDARD of the SAME language must also
    have the same ORDERED sequences (a swap of two values is a violation)."""
    if reference not in texts:
        return []
    ref = numeric_tokens(texts[reference])
    ref_units = Counter(unit_powers(texts[reference]))
    out = []
    for cond in sorted(texts):
        if cond == reference:
            continue
        got = numeric_tokens(texts[cond])
        if got != ref:
            out.append(f"{cond}: numeric tokens differ from {reference}: {_diff(ref, got)}")
        got_units = Counter(unit_powers(texts[cond]))
        if got_units != ref_units:
            out.append(
                f"{cond}: unit powers differ from {reference}: {_diff(ref_units, got_units)}"
            )
    for var_cond, std_cond in sorted(VARIANT_OF.items()):
        if var_cond not in texts or std_cond not in texts:
            continue
        for what, fn in (("numeric tokens", numeric_sequence), ("unit powers", unit_powers)):
            a, b = fn(texts[std_cond]), fn(texts[var_cond])
            if a != b and Counter(a) == Counter(b):
                out.append(
                    f"{var_cond}: {what} are reordered relative to {std_cond}: {_order_diff(a, b)}"
                )
    return out


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    standard: str | None
    entry: Mapping[str, Any]


def _parse_log(log: Sequence[Any], variant: str) -> tuple[list[_Span], list[str]]:
    spans: list[_Span] = []
    problems: list[str] = []
    for i, entry in enumerate(log):
        if not isinstance(entry, Mapping):
            problems.append(f"entry {i} is not an object")
            continue
        pair = next(((a, b) for a, b in _OFFSET_KEYS if a in entry and b in entry), None)
        if pair is None:
            problems.append(f"entry {i} has no variant offsets (variant_start/variant_end)")
            continue
        start, end = entry[pair[0]], entry[pair[1]]
        if (
            not isinstance(start, int)
            or not isinstance(end, int)
            or isinstance(start, bool)
            or isinstance(end, bool)
            or not 0 <= start <= end <= len(variant)
        ):
            problems.append(f"entry {i} offsets {start!r}..{end!r} out of range")
            continue
        surface = entry.get("surface")
        if surface is not None and variant[start:end] != surface:
            problems.append(f"entry {i} surface {surface!r} != variant text {variant[start:end]!r}")
        std = next((entry[k] for k in _STANDARD_KEYS if isinstance(entry.get(k), str)), None)
        spans.append(_Span(start, end, std, entry))
    spans.sort(key=lambda s: (s.start, s.end))
    for a, b in pairwise(spans):
        if b.start < a.end:
            problems.append(f"spans {a.start}..{a.end} and {b.start}..{b.end} overlap")
    return spans, problems


def substitution_issues(standard: str, variant: str, log: Sequence[Any] | None) -> list[str]:
    """RD 5.1 invariant 4: ``variant`` equals ``standard`` outside the logged spans.

    With ``standard_surface`` on every entry the STANDARD text is reconstructed exactly;
    otherwise the text outside the spans must occur in STANDARD in order, anchored at both
    ends, with only the span positions free (greedy leftmost matching, which is exact for this
    gap pattern). ``log is None`` returns [] (the check does not apply)."""
    if log is None:
        return []
    spans, problems = _parse_log(log, variant)
    if problems:
        return [f"substitution_log malformed: {p}" for p in problems]
    outside: list[str] = []
    pos = 0
    for s in spans:
        outside.append(variant[pos : s.start])
        pos = s.end
    outside.append(variant[pos:])
    if spans and all(s.standard is not None for s in spans):
        rebuilt = outside[0] + "".join(
            (s.standard or "") + seg for s, seg in zip(spans, outside[1:], strict=True)
        )
        if rebuilt != standard:
            return [
                "variant outside logged spans differs from standard: "
                + _first_diff(rebuilt, standard)
            ]
        return []
    if not spans:
        if variant != standard:
            return [
                "variant differs from standard but no span is logged: "
                + _first_diff(variant, standard)
            ]
        return []
    head, *middle, tail = outside
    if not standard.startswith(head):
        return [
            f"text before the first logged span differs: {_first_diff(head, standard[: len(head)])}"
        ]
    cur = len(head)
    for seg in middle:
        found = standard.find(seg, cur)
        if found < 0:
            return [f"text between logged spans not found in standard: {seg[:40]!r}"]
        cur = found + len(seg)
    if len(standard) - len(tail) < cur or not standard.endswith(tail):
        return [f"text after the last logged span differs: {tail[-40:]!r}"]
    return []


def _first_diff(a: str, b: str) -> str:
    n = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    return f"at char {n}: {a[n : n + 20]!r} vs {b[n : n + 20]!r}"


# --- strict substitution log (thesis_v1) ----------------------------------------------------

# Glossary languages a VARIANT condition may draw its substitutions from.
VARIANT_LANGUAGES: Mapping[str, tuple[str, ...]] = {
    "RU_VARIANT": ("ru",),
    "KZ_VARIANT": ("kk",),
    "MIXED_VARIANT": ("ru", "kk"),
}
MIN_STEM = 4  # a shared stem must be at least this long
MAX_ENDING = 2  # characters at the end of a glossary word an inflection may replace


@dataclass(frozen=True)
class GlossaryPair:
    concept_key: str
    language: str
    standard_form: str
    variant_form: str
    status: str


def _words(text: str) -> list[str]:
    return text.casefold().split()


def _word_matches(word: str, form_word: str) -> bool:
    if word == form_word:
        return True
    n = 0
    for a, b in zip(word, form_word, strict=False):
        if a != b:
            break
        n += 1
    return n >= MIN_STEM and n >= len(form_word) - MAX_ENDING


def form_matches(surface: str, form: str) -> bool:
    """Case-insensitive match of a logged surface against a glossary form, word by word.

    Deliberately simple (no morphology): a word matches when it is identical, or when it
    shares with the glossary word a prefix (stem) of at least ``MIN_STEM`` characters that
    covers the glossary word up to its last ``MAX_ENDING`` characters. This admits Russian
    case endings (``Исполнитель`` -> ``Исполнителя``) and Kazakh suffixes (``мердігер`` ->
    ``мердігерге``) but not a different word with the same first letters. Words shorter than
    ``MIN_STEM`` + their ending must match exactly; the word count must be equal."""
    s, f = _words(surface), _words(form)
    return (
        bool(s) and len(s) == len(f) and all(_word_matches(a, b) for a, b in zip(s, f, strict=True))
    )


def strict_substitution_issues(
    standard: str,
    variant: str,
    log: Sequence[Any],
    *,
    languages: Sequence[str],
    terms: Iterable[GlossaryPair],
) -> list[str]:
    """thesis_v1 validation of a present ``substitution_log`` (see module docstring (d)).

    STANDARD offsets are derived from the VARIANT offsets (the text outside the spans is
    identical, so each span starts at its variant offset shifted by the length changes of the
    spans before it); an explicit ``standard_start`` must agree."""
    spans, problems = _parse_log(log, variant)
    if problems:
        return [f"substitution_log malformed: {p}" for p in problems]
    missing = [
        f"span {sp.start}..{sp.end}: entry needs both standard_surface and variant_surface"
        for sp in spans
        if not isinstance(sp.entry.get("standard_surface"), str)
        or not isinstance(sp.entry.get("variant_surface"), str)
    ]
    if missing:  # STANDARD offsets cannot be derived without every standard_surface
        return missing
    usable = [t for t in terms if t.status != "rejected" and t.language in languages]
    out: list[str] = []
    delta = 0
    rebuilt: list[str] = []
    pos = 0
    for sp in spans:
        entry = sp.entry
        where = f"span {sp.start}..{sp.end}"
        std_surface = str(entry["standard_surface"])
        var_surface = str(entry["variant_surface"])
        if variant[sp.start : sp.end] != var_surface:
            out.append(
                f"{where}: variant_surface {var_surface!r} != VARIANT text "
                f"{variant[sp.start : sp.end]!r}"
            )
        std_start = sp.start + delta
        explicit = entry.get("standard_start")
        if explicit is not None and explicit != std_start:
            out.append(f"{where}: standard_start {explicit!r} != computed {std_start}")
        std_slice = standard[std_start : std_start + len(std_surface)]
        if std_slice != std_surface:
            out.append(
                f"{where}: standard_surface {std_surface!r} != STANDARD text {std_slice!r} "
                f"at {std_start}"
            )
        if not any(
            form_matches(std_surface, t.standard_form) and form_matches(var_surface, t.variant_form)
            for t in usable
        ):
            out.append(
                f"{where}: pair ({std_surface!r} -> {var_surface!r}) matches no non-rejected "
                f"glossary term in language {'/'.join(languages)}"
            )
        delta += len(std_surface) - (sp.end - sp.start)
        rebuilt.append(variant[pos : sp.start] + std_surface)
        pos = sp.end
    if out:
        return out
    rebuilt.append(variant[pos:])
    if "".join(rebuilt) != standard:
        return [
            "text outside the logged spans is not identical to STANDARD: "
            + _first_diff("".join(rebuilt), standard)
        ]
    return []


@dataclass(frozen=True)
class SourceDoc:
    ref: str
    group: str
    file_sha256: str | None


def source_document_issues(docs: Iterable[SourceDoc]) -> list[tuple[str, str]]:
    """(sample_ref, message) for excerpts sharing a source document with another excerpt."""
    by_group: dict[str, list[str]] = {}
    by_file: dict[str, list[str]] = {}
    refs: Counter[str] = Counter()
    for d in docs:
        refs[d.ref] += 1
        by_group.setdefault(d.group.strip(), []).append(d.ref)
        if d.file_sha256:
            by_file.setdefault(d.file_sha256.lower(), []).append(d.ref)
    out: list[tuple[str, str]] = []
    for ref, n in sorted(refs.items()):
        if n > 1:
            out.append((ref, f"source_doc_ref {ref!r} used by {n} excerpts"))
    for group, members in sorted(by_group.items()):
        if len(members) > 1:
            for ref in sorted(members):
                others = sorted(m for m in members if m != ref)
                out.append((ref, f"source_doc_group {group!r} shared with {others}"))
    for sha, members in sorted(by_file.items()):
        if len(members) > 1:
            for ref in sorted(members):
                others = sorted(m for m in members if m != ref)
                out.append((ref, f"source_file_sha256 {sha[:12]} shared with {others}"))
    return out


@dataclass(frozen=True)
class GlossaryTermView:
    concept_key: str
    language: str
    attestation: str | None
    valid_a: bool | None
    valid_b: bool | None
    status: str


def glossary_term_issues(terms: Iterable[GlossaryTermView]) -> list[str]:
    """RD 6 validity for a FINAL freeze: accepted terms need attestation and both ratings true;
    undecided (``candidate``) terms must be decided first; ``rejected`` terms are ignored.

    Note: the schema stores the two ratings as booleans only; that they come from two distinct
    reviewers cannot be verified without reviewer identity columns (needs a migration)."""
    out: list[str] = []
    n_accepted = 0
    for t in sorted(terms, key=lambda x: (x.concept_key, x.language)):
        key = f"{t.concept_key}/{t.language}"
        if t.status == "rejected":
            continue
        if t.status != "accepted":
            out.append(f"{key}: status {t.status!r} is undecided (accept or reject before freeze)")
            continue
        n_accepted += 1
        if not (t.attestation or "").strip():
            out.append(f"{key}: attestation is empty")
        if t.valid_a is not True:
            out.append(f"{key}: valid_a is {t.valid_a!r} (reviewer A must rate it valid)")
        if t.valid_b is not True:
            out.append(f"{key}: valid_b is {t.valid_b!r} (reviewer B must rate it valid)")
    if n_accepted == 0:
        out.append("glossary has no accepted terms")
    return out


# --- (f) glossary value terms vs the frozen normaliser (protocol A6/A7) --------------------

# Glossary categories whose terms are VALUES of a scored field (``GlossaryTermSpec.category``;
# DB check: role_label, document_label, field_label, boq_header, unit). Only ``unit`` is a value
# category: the other four are LABELS (cues telling where a value is, e.g. "Заказчик" /
# "Тапсырыс беруші"); labels are never normalised, so they are out of scope. ``field_scope``
# cannot make this distinction (for a label it lists the fields the label is a cue for), so it
# is not used. Legal forms and currencies have no category in the schema; callers map them
# explicitly via ``value_fields`` (e.g. ``{"legal_form_llp": "customer", "kzt": "currency"}``).
VALUE_CATEGORY_FIELDS: Mapping[str, str] = {"unit": "unit"}
# ``parse_status`` results that mean "the normaliser understood the value".
_PARSED_STATUSES = frozenset({"parsed", "parsed_month"})


@dataclass(frozen=True)
class GlossaryFormView:
    """One glossary row (concept x language) with its two surface forms."""

    concept_key: str
    language: str
    standard_form: str
    variant_form: str
    category: str
    status: str = "accepted"


def _value_field(term: GlossaryFormView, mapping: Mapping[str, str | None]) -> str | None:
    """Scored field whose VALUE this term is; ``None`` for label terms. A ``concept_key`` entry
    in the mapping takes precedence over a ``category`` entry; a ``None`` value marks a label."""
    if term.concept_key in mapping:
        return mapping[term.concept_key]
    return mapping.get(term.category)


def _labels(items: Iterable[str]) -> str:
    return ", ".join(sorted(set(items)))


def glossary_normaliser_issues(
    terms: Iterable[GlossaryFormView],
    normalize_fn: Callable[[str, object], str | None] = normalize,
    *,
    value_fields: Mapping[str, str | None] | None = None,
    parse_status_fn: Callable[[str, object], str] | None = parse_status,
) -> list[str]:
    """Check that the normaliser agrees with the glossary on value terms (protocol A6/A7).

    Value terms are rows whose ``category`` maps to a field in ``VALUE_CATEGORY_FIELDS`` or
    whose ``concept_key`` / ``category`` maps to a field in ``value_fields`` (concept key wins;
    ``value_fields`` extends and overrides the defaults; mapping a key to ``None`` marks it as a
    label). All other rows are labels and are skipped. ``rejected`` rows are skipped (not
    approved equivalents); ``candidate`` rows are checked so problems surface before
    acceptance. Both forms of every row of a concept, in every language, are one equivalence
    class (the gold value is language-invariant).

    Reports, sorted:
    - ``split``: forms of ONE concept normalise to different canonicals (a model using an
      approved equivalent would be scored wrong);
    - ``merge``: forms of DIFFERENT concepts normalise to the same canonical of the same field
      (the normaliser merges what the glossary keeps apart);
    - ``empty``: a form normalises to nothing;
    - ``unparsed``: ``parse_status_fn`` reports the form as not parsed (only fields for which it
      is defined, i.e. date/deadline; it raises ``ValueError`` elsewhere and is skipped);
    - ``unknown field``: a mapping names a field the normaliser does not know.
    """
    mapping: dict[str, str | None] = {**VALUE_CATEGORY_FIELDS, **(value_fields or {})}
    out: list[str] = []
    # concept -> (field, canonical) -> labels ; (field, canonical) -> concept -> labels
    by_concept: dict[str, dict[tuple[str, str], set[str]]] = defaultdict(lambda: defaultdict(set))
    by_canonical: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for t in terms:
        if t.status == "rejected":
            continue
        field = _value_field(t, mapping)
        if field is None:
            continue
        if field not in FIELD_KINDS:
            out.append(
                f"glossary/normaliser unknown field: {t.concept_key}/{t.language} maps to "
                f"{field!r}, which is not a scored field"
            )
            continue
        for role, form in (("standard", t.standard_form), ("variant", t.variant_form)):
            label = f"{t.language}/{role} {form!r}"
            canonical = normalize_fn(field, form)
            if canonical is None:
                out.append(
                    f"glossary/normaliser empty: {t.concept_key} {label} normalises to nothing "
                    f"(field {field})"
                )
                continue
            if parse_status_fn is not None:
                try:
                    status = parse_status_fn(field, form)
                except ValueError:
                    status = None
                if status is not None and status not in _PARSED_STATUSES:
                    out.append(
                        f"glossary/normaliser unparsed: {t.concept_key} {label} is not parsed "
                        f"for field {field} (parse_status {status!r})"
                    )
            by_concept[t.concept_key][(field, canonical)].add(label)
            by_canonical[(field, canonical)][t.concept_key].add(label)
    for concept, groups in by_concept.items():
        if len(groups) > 1:
            parts = "; ".join(
                f"{f}={c!r} <- {_labels(labels)}" for (f, c), labels in sorted(groups.items())
            )
            out.append(
                f"glossary/normaliser split: {concept}: approved equivalents normalise to "
                f"different canonicals: {parts}"
            )
    for (field, canonical), concepts in by_canonical.items():
        if len(concepts) > 1:
            parts = "; ".join(f"{k} <- {_labels(v)}" for k, v in sorted(concepts.items()))
            out.append(
                f"glossary/normaliser merge: {field}={canonical!r}: different concepts "
                f"normalise to the same canonical: {parts}"
            )
    return sorted(out)
