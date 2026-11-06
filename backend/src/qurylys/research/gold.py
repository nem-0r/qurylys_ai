"""Resolve the locked gold set from append-only labels (RESEARCH_DESIGN 7).

Per unit (variant-or-None, field, line_key): the latest non-superseded adjudicator label wins;
otherwise annotators A and B must agree on (flag, canonical value); otherwise the unit is
unresolved and scoring refuses to run (a gold value is never invented). `ambiguous` resolves
to an excluded unit that is not scored for any condition.
"""

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from qurylys.db.research_models import GoldLabel, GoldLine, ResearchSample, SampleVariant
from qurylys.evaluation.grounding import GroundingIndex
from qurylys.evaluation.models import (
    BOQ_ALL_FIELDS,
    CONDITION_SPECIFIC_FIELDS,
    CONTRACT_FIELDS,
    AgreementRow,
    GoldValue,
)
from qurylys.evaluation.normalize import party_core
from qurylys.research.errors import ResearchError
from qurylys.research.hashing import canonical_json, sha256_json

UnitKey = tuple[Any, str, str]  # (sample_variant_id | None, field_name, line_key)
# Categorical fields whose chance-corrected agreement is reported and gated (RESEARCH_DESIGN 7).
CATEGORICAL_FIELDS = ("currency", "unit")
NOT_PRESENT_FLAG = "not_present_flag"  # pseudo-field: kappa of the NOT_PRESENT decision (RD 7)
# RD 7 thresholds, fixed before labelling; enforced at freeze of a final dataset.
MIN_PERCENT_AGREEMENT = 0.90
MIN_KAPPA = 0.80


class UnresolvedGoldError(ResearchError):
    slug = "gold-unresolved"
    status = 409


@dataclass(frozen=True)
class ResolvedUnit:
    value: GoldValue
    status: str  # agreed | adjudicated | excluded


@dataclass
class SampleGold:
    sample_id: Any
    ref: str
    doc_type: str
    units: dict[UnitKey, ResolvedUnit] = field(default_factory=dict)
    lines: list[tuple[str, str]] = field(default_factory=list)  # (line_key, item_code_canonical)

    def for_variant(self, variant_id: Any) -> dict[tuple[str, str], GoldValue]:
        """Invariant gold overlaid with the condition-specific gold of this variant."""
        out: dict[tuple[str, str], GoldValue] = {}
        for (vid, fname, lkey), unit in self.units.items():
            if vid is None:
                out[(fname, lkey)] = unit.value
        for (vid, fname, lkey), unit in self.units.items():
            if vid == variant_id:
                out[(fname, lkey)] = unit.value
        return out


def _sig(lab: GoldLabel) -> tuple[str, str | None]:
    return (lab.flag, None if lab.flag != "value" else lab.canonical_value)


def _gold_value(lab: GoldLabel, extra_forms: Sequence[str] = ()) -> GoldValue:
    if lab.flag == "ambiguous":
        return GoldValue(None, (), excluded=True)
    if lab.flag == "not_present":
        return GoldValue(None)
    forms = tuple(dict.fromkeys(f for f in [*(lab.accepted_forms or []), *extra_forms] if f != ""))
    return GoldValue(lab.canonical_value, forms)


def _heads(labels: Sequence[GoldLabel]) -> dict[tuple[str, UnitKey], GoldLabel]:
    superseded = {lab.supersedes_id for lab in labels if lab.supersedes_id}
    heads: dict[tuple[str, UnitKey], GoldLabel] = {}
    for lab in sorted(labels, key=lambda x: (x.created_at, x.id)):
        if lab.id in superseded:
            continue
        heads[(lab.role, (lab.sample_variant_id, lab.field_name, lab.line_key))] = lab
    return heads


def resolve_labels(labels: Sequence[GoldLabel]) -> tuple[dict[UnitKey, ResolvedUnit], list[str]]:
    """(resolved units, human-readable problems for unresolved units)."""
    heads = _heads(labels)
    keys = {k for _, k in heads}
    units: dict[UnitKey, ResolvedUnit] = {}
    problems: list[str] = []
    for key in sorted(keys, key=str):
        adj, a, b = (heads.get((r, key)) for r in ("adjudicator", "A", "B"))
        if adj is not None:
            lab, status = adj, "adjudicated"
            value = _gold_value(adj)
        elif a is not None and b is not None and _sig(a) == _sig(b):
            lab, status = a, "agreed"
            value = _gold_value(a, b.accepted_forms or [])
        else:
            what = "A/B disagree and no adjudication" if a and b else "missing annotator A or B"
            problems.append(f"{key[1]}{'/' + key[2] if key[2] else ''}: {what}")
            continue
        if lab.flag == "ambiguous":
            status = "excluded"
        units[key] = ResolvedUnit(value, status)
    return units, problems


def load_gold(session: Session, dataset_id: Any) -> dict[Any, SampleGold]:
    """Resolved gold for every sample of the dataset; raises if any unit is unresolved."""
    out: dict[Any, SampleGold] = {}
    problems: list[str] = []
    samples = session.scalars(
        select(ResearchSample)
        .where(ResearchSample.dataset_id == dataset_id)
        .order_by(ResearchSample.source_doc_ref)
    ).all()
    for s in samples:
        labels = list(session.scalars(select(GoldLabel).where(GoldLabel.sample_id == s.id)))
        units, probs = resolve_labels(labels)
        problems += [f"{s.source_doc_ref}: {p}" for p in probs]
        lines = [
            (gl.line_key, gl.item_code_canonical)
            for gl in session.scalars(
                select(GoldLine).where(GoldLine.sample_id == s.id).order_by(GoldLine.row_order)
            )
        ]
        out[s.id] = SampleGold(s.id, s.source_doc_ref, s.doc_type, units, lines)
    if problems:
        raise UnresolvedGoldError("gold set has unresolved units", details=problems)
    return out


def expected_units(doc_type: str, line_keys: Sequence[str]) -> set[tuple[str, str]]:
    """The complete condition-invariant gold-unit matrix of one excerpt: (field, line_key) that
    must be resolved (value, NOT_PRESENT or excluded) before freeze. BoQ `description` is a
    primary field (D18, aligned to A6 by D32) but condition-specific: it is required once per
    condition text and checked separately in ``gold_unit_issues``."""
    if doc_type == "contract":
        return {(f, "") for f in CONTRACT_FIELDS}
    return {
        (f, lk) for lk in line_keys for f in BOQ_ALL_FIELDS if f not in CONDITION_SPECIFIC_FIELDS
    }


def gold_unit_issues(
    doc_type: str,
    labels: Sequence[GoldLabel],
    line_keys: Sequence[str],
    variants: Mapping[Any, str] | None = None,
) -> list[tuple[str, str]]:
    """(code, message) for an incomplete / unresolved / malformed gold matrix of one excerpt.

    ``variants`` ({sample_variant_id: condition}) enables the BoQ `description` checks: a
    resolved label per line and condition, and the same exclusion decision in every condition
    (excluded units are removed for all conditions, ANALYSIS_PLAN §1)."""
    out: list[tuple[str, str]] = []
    units, problems = resolve_labels(labels)
    out += [("unresolved_gold", p) for p in problems]
    allowed = CONTRACT_FIELDS if doc_type == "contract" else BOQ_ALL_FIELDS
    known_lines = set(line_keys) if doc_type == "boq" else {""}
    for lab in labels:
        if lab.field_name not in allowed or lab.line_key not in known_lines:
            out.append(
                ("unknown_gold_unit", f"label for unknown unit {lab.field_name}/{lab.line_key!r}")
            )
        elif lab.sample_variant_id is not None and lab.field_name != "description":
            out.append(
                ("condition_specific_invariant", f"{lab.field_name} must not be condition-specific")
            )
    labelled = {(f, lk) for (vid, f, lk) in units if vid is None}
    labelled |= {(lab.field_name, lab.line_key) for lab in labels if lab.sample_variant_id is None}
    for f, lk in sorted(expected_units(doc_type, line_keys) - labelled):
        out.append(("missing_gold_unit", f"no gold labels for {f}{'/' + lk if lk else ''}"))
    if doc_type == "boq" and variants:
        for lk in line_keys:
            excluded_flags = []
            for vid, cond in sorted(variants.items(), key=lambda kv: kv[1]):
                unit = units.get((vid, "description", lk))
                if unit is None:
                    out.append(
                        ("missing_gold_unit", f"no gold labels for description/{lk} in {cond}")
                    )
                else:
                    excluded_flags.append(unit.value.excluded)
            if len(set(excluded_flags)) > 1:
                out.append(
                    (
                        "description_exclusion_inconsistent",
                        f"description/{lk} is excluded in some conditions but not in all",
                    )
                )
    return sorted(set(out))


def _grounded(field: str, value: GoldValue, index: GroundingIndex) -> bool:
    assert value.canonical is not None
    if index.is_grounded(field, value.canonical):
        return True
    if field in ("customer", "contractor"):
        return any(index.is_grounded(field, f"|{party_core(f)}") for f in value.accepted)
    return any(index.is_grounded(field, f) for f in value.accepted)


def invariant_issues(sample_gold: "SampleGold", variants: Sequence[SampleVariant]) -> list[str]:
    """RD 5.1 invariant 1, checked against the actual stored texts: every resolved gold value
    (or an accepted form) must be found by the frozen scanner of its field in every condition
    text it applies to. A changed digit or value in one condition therefore blocks freeze."""
    out: list[str] = []
    for v in sorted(variants, key=lambda x: x.condition):
        index = GroundingIndex(v.text)
        for (fname, lkey), value in sorted(sample_gold.for_variant(v.id).items()):
            if value.excluded or value.not_present:
                continue
            if not _grounded(fname, value, index):
                where = f"{fname}{'/' + lkey if lkey else ''}"
                out.append(f"{v.condition}: gold {where}={value.canonical!r} not found in text")
    return out


def span_issues(
    labels: Sequence[GoldLabel],
    variant_texts: Mapping[Any, str],
    base_text: str | None,
) -> list[tuple[str, str]]:
    """RD 7 supporting-span rule for the live (non-superseded) labels of one excerpt.

    Every label that carries a value (not NOT_PRESENT, not ambiguous) needs ``supporting_span``,
    and that span must occur in the verified text it refers to: the label's own condition text
    for condition-specific labels (BoQ description), otherwise the base excerpt text (RU_STANDARD,
    the original). With ``span_char_start``/``span_char_end`` the text slice at exactly those
    offsets must equal the span; without offsets the span must occur anywhere in the text.
    ``variant_texts`` is {sample_variant_id: text}; ``base_text`` is None if the base text is
    absent (reported elsewhere as missing_condition)."""
    out: list[tuple[str, str]] = []
    for (role, (vid, fname, lkey)), lab in sorted(
        _heads(labels).items(), key=lambda kv: str(kv[0])
    ):
        if lab.flag != "value":
            continue
        where = f"{fname}{'/' + lkey if lkey else ''} (annotator {role})"
        span = lab.supporting_span
        if span is None or not span.strip():
            out.append(("missing_span", f"{where}: supporting_span is required"))
            continue
        text = variant_texts.get(vid) if vid is not None else base_text
        if text is None:
            continue
        start, end = lab.span_char_start, lab.span_char_end
        if (start is None) != (end is None):
            out.append(
                ("span_offset_mismatch", f"{where}: span_char_start/end must come as a pair")
            )
        elif start is not None and end is not None:
            if not 0 <= start < end <= len(text) or text[start:end] != span:
                got = text[start:end] if 0 <= start < end <= len(text) else "<out of range>"
                out.append(
                    (
                        "span_offset_mismatch",
                        f"{where}: text[{start}:{end}]={got!r} differs from span {span!r}",
                    )
                )
        elif span not in text:
            out.append(("span_not_in_text", f"{where}: span {span!r} does not occur in the text"))
    return sorted(set(out))


def gold_set_sha256(session: Session, dataset_id: Any) -> str:
    """Hash of everything scoring depends on (RD 15.2 "gold set hash"): the resolved units
    (canonical value, accepted forms, NOT_PRESENT, exclusion, status), the ordered gold-line
    definitions, and the full label history (chronology/supersession drive resolution).
    Rows are sorted by their canonical JSON, so nulls never reach a comparison."""
    out = []
    samples = session.scalars(
        select(ResearchSample)
        .where(ResearchSample.dataset_id == dataset_id)
        .order_by(ResearchSample.source_doc_ref)
    ).all()
    for s in samples:
        conds: dict[Any, str] = dict(
            session.execute(
                select(SampleVariant.id, SampleVariant.condition).where(
                    SampleVariant.sample_id == s.id
                )
            ).all()
        )
        labels = list(session.scalars(select(GoldLabel).where(GoldLabel.sample_id == s.id)))
        units, problems = resolve_labels(labels)
        resolved = [
            [
                conds.get(vid) if vid else None,
                f,
                lk,
                u.status,
                u.value.canonical,
                list(u.value.accepted),
                u.value.not_present,
                u.value.excluded,
            ]
            for (vid, f, lk), u in units.items()
        ]

        # Chronology as relative order (resolution uses latest head + supersession), so
        # identical label histories hash identically regardless of wall-clock import time.
        ordered = sorted(labels, key=lambda x: (x.created_at, x.id))
        pos = {lab.id: i for i, lab in enumerate(ordered)}
        history = [
            [
                pos[lab.id],
                conds.get(lab.sample_variant_id) if lab.sample_variant_id else None,
                lab.field_name,
                lab.line_key,
                lab.role,
                lab.annotator,
                lab.flag,
                lab.raw_value,
                lab.canonical_value,
                list(lab.accepted_forms or []),
                pos.get(lab.supersedes_id) if lab.supersedes_id else None,
                # supporting evidence is part of the gold (RD 7); appended only when present so
                # hashes of span-less (pre-0015) datasets are unchanged
                *(
                    [lab.supporting_span, lab.span_char_start, lab.span_char_end]
                    if lab.supporting_span is not None
                    else []
                ),
            ]
            for lab in ordered
        ]
        lines = [
            [gl.line_key, gl.row_order, gl.item_code_canonical]
            for gl in session.scalars(
                select(GoldLine).where(GoldLine.sample_id == s.id).order_by(GoldLine.row_order)
            )
        ]
        out.append(
            {
                "sample": s.source_doc_ref,
                "lines": lines,
                "resolved": sorted(resolved, key=canonical_json),
                "unresolved": sorted(problems),
                "labels": history,
            }
        )
    return sha256_json(out)


def cohen_kappa(a: Sequence[str], b: Sequence[str]) -> float | None:
    """Cohen's kappa for two raters; None when undefined (no items or expected agreement 1)."""
    n = len(a)
    if n == 0 or n != len(b):
        return None
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb.get(k, 0) for k in ca) / (n * n)
    if pe >= 1.0:
        return None
    return (po - pe) / (1.0 - pe)


def agreement_rows(session: Session, dataset_id: Any) -> list[AgreementRow]:
    """agreement.csv: per (doc_type, field) A-vs-B agreement on canonical values (RD 7)."""
    samples = session.scalars(
        select(ResearchSample).where(ResearchSample.dataset_id == dataset_id)
    ).all()
    n_units: dict[tuple[str, str], int] = defaultdict(int)
    n_agree: dict[tuple[str, str], int] = defaultdict(int)
    n_adj: dict[tuple[str, str], int] = defaultdict(int)
    n_excl: dict[tuple[str, str], int] = defaultdict(int)
    pairs: dict[tuple[str, str], tuple[list[str], list[str]]] = defaultdict(lambda: ([], []))
    for s in samples:
        labels = list(session.scalars(select(GoldLabel).where(GoldLabel.sample_id == s.id)))
        heads = _heads(labels)
        units, _ = resolve_labels(labels)
        for key, unit in units.items():
            k = (s.doc_type, key[1])
            if unit.status == "adjudicated":
                n_adj[k] += 1
            if unit.status == "excluded":
                n_excl[k] += 1
            a, b = heads.get(("A", key)), heads.get(("B", key))
            if a is None or b is None:
                continue
            n_units[k] += 1
            n_agree[k] += int(_sig(a) == _sig(b))
            if key[1] in CATEGORICAL_FIELDS:
                pairs[k][0].append(f"{_sig(a)}")
                pairs[k][1].append(f"{_sig(b)}")
    rows = []
    for k in sorted(set(n_units) | set(n_adj) | set(n_excl)):
        n = n_units.get(k, 0)
        kappa = cohen_kappa(*pairs[k]) if k in pairs else None
        rows.append(
            AgreementRow(
                k[0],
                k[1],
                n,
                n_agree.get(k, 0),
                (n_agree.get(k, 0) / n) if n else 0.0,
                kappa,
                n_adj.get(k, 0),
                n_excl.get(k, 0),
            )
        )
    return rows
