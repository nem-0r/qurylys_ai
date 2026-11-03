"""Resolve the locked gold set from append-only labels (RESEARCH_DESIGN 7).

Per unit (variant-or-None, field, line_key): the latest non-superseded adjudicator label wins;
otherwise annotators A and B must agree on (flag, canonical value); otherwise the unit is
unresolved and scoring refuses to run (a gold value is never invented). `ambiguous` resolves
to an excluded unit that is not scored for any condition.
"""

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from qurylys.db.research_models import GoldLabel, GoldLine, ResearchSample
from qurylys.evaluation.models import AgreementRow, GoldValue
from qurylys.research.dataset import CATEGORICAL_FIELDS
from qurylys.research.errors import ResearchError

UnitKey = tuple[Any, str, str]  # (sample_variant_id | None, field_name, line_key)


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
