"""Dataset import from a directory manifest (JSON), validation, agreement and freezing.

Directory layout::

    <dir>/manifest.json      # see DatasetManifest below
    <dir>/texts/*.txt        # condition texts referenced by variants[*].file (or inline "text")

Only synthetic fixtures live in git; real datasets keep texts outside the repo (CLAUDE.md).
Import never labels anything: gold labels come from the manifest as written by people.
"""

import json
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, aliased

from qurylys.db.research_models import (
    CONDITIONS,
    Glossary,
    GlossaryTerm,
    GoldLabel,
    GoldLine,
    ResearchDataset,
    ResearchSample,
    SampleVariant,
)
from qurylys.research.errors import DatasetImportError, DatasetValidationError, NotFoundError
from qurylys.research.hashing import sha256_json, sha256_text
from qurylys.research.plan import VariantRef

CONDITION_AXES: dict[str, tuple[str, str]] = {
    "RU_STANDARD": ("ru", "standard"),
    "RU_VARIANT": ("ru", "variant"),
    "KZ_STANDARD": ("kk", "standard"),
    "KZ_VARIANT": ("kk", "variant"),
    "MIXED_STANDARD": ("mixed", "standard"),
    "MIXED_VARIANT": ("mixed", "variant"),
}
DEFAULT_COUNTS: dict[str, dict[str, int]] = {
    "final": {"contract": 15, "boq": 15},
    "pilot": {"contract": 2, "boq": 3},
}
NOT_PRESENT = "NOT_PRESENT"
# Categorical fields whose chance-corrected agreement is reported (RESEARCH_DESIGN 7).
CATEGORICAL_FIELDS = ("currency", "unit")

KappaFn = Callable[[Sequence[str], Sequence[str]], float]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VariantSpec(_Strict):
    file: str | None = None
    text: str | None = None
    sha256: str | None = None
    construction_method: str
    substitution_log: list[Any] | None = None
    substitution_count: int = 0
    segment_language_map: dict[str, Any] | None = None
    invariants_passed: bool | None = None
    verified_by: str | None = None
    verified_at: datetime | None = None


class GoldLineSpec(_Strict):
    line_key: str
    row_order: int
    item_code_canonical: str


class GoldLabelSpec(_Strict):
    field_name: str
    line_key: str = ""
    condition: str | None = None  # set only for condition-specific fields (BoQ description)
    annotator: str
    role: Literal["A", "B", "adjudicator"]
    raw_value: str | None = None
    canonical_value: str | None = None
    accepted_forms: list[str] | None = None
    flag: Literal["value", "not_present", "ambiguous"] = "value"
    rationale: str | None = None
    guideline_version: str | None = None
    normalization_sha256: str | None = None


class SampleSpec(_Strict):
    source_doc_ref: str
    source_doc_group: str
    doc_type: Literal["contract", "boq"]
    origin: Literal["public", "permission_granted", "synthetic"]
    license_note: str
    provenance_url: str | None = None
    source_file_sha256: str | None = None
    obtained_at: date | None = None
    anonymized_by: str | None = None
    anonymization_status: Literal["pending", "done", "not_needed"] = "pending"
    text_verified_by: str | None = None
    text_verified_at: datetime | None = None
    selection_rank: int | None = None
    status: str = "text_verified"
    variants: dict[str, VariantSpec]
    gold_lines: list[GoldLineSpec] = []
    gold_labels: list[GoldLabelSpec] = []


class GlossaryTermSpec(_Strict):
    concept_key: str
    language: Literal["ru", "kk"]
    standard_form: str
    variant_form: str
    field_scope: list[str] = []
    category: str
    attestation: str
    valid_a: bool | None = None
    valid_b: bool | None = None
    status: str = "accepted"


class GlossarySpec(_Strict):
    name: str
    version: int
    terms: list[GlossaryTermSpec]


class DatasetManifest(_Strict):
    name: str
    version: int
    kind: Literal["pilot", "final", "synthetic"]
    hosted_use_permitted: bool = False
    glossary: GlossarySpec | None = None
    samples: list[SampleSpec]


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _read_text(base: Path, spec: VariantSpec, where: str) -> str:
    if (spec.file is None) == (spec.text is None):
        raise DatasetImportError(f"{where}: exactly one of 'file' or 'text' is required")
    if spec.text is not None:
        return _nfc(spec.text)
    assert spec.file is not None
    path = (base / spec.file).resolve()
    if not path.is_relative_to(base.resolve()):
        raise DatasetImportError(f"{where}: file escapes the dataset directory")
    if not path.is_file():
        raise DatasetImportError(f"{where}: file not found: {spec.file}")
    return _nfc(path.read_text(encoding="utf-8"))


def import_dataset(session: Session, directory: Path) -> ResearchDataset:
    """Create dataset, samples, variants, gold lines and labels. Caller commits.

    Structural problems that make rows impossible (unknown condition, bad file, hash mismatch)
    raise DatasetImportError. Completeness rules are reported by validate_dataset instead, so a
    half-built dataset can be imported, inspected and completed.
    """
    manifest_path = directory / "manifest.json"
    if not manifest_path.is_file():
        raise DatasetImportError(f"manifest.json not found in {directory}")
    try:
        manifest = DatasetManifest.model_validate(json.loads(manifest_path.read_text("utf-8")))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise DatasetImportError(f"invalid manifest: {exc}") from exc

    exists = session.scalar(
        select(ResearchDataset.id).where(
            ResearchDataset.name == manifest.name, ResearchDataset.version == manifest.version
        )
    )
    if exists is not None:
        raise DatasetImportError(f"dataset {manifest.name} v{manifest.version} already exists")

    refs = [s.source_doc_ref for s in manifest.samples]
    if len(set(refs)) != len(refs):
        raise DatasetImportError("duplicate source_doc_ref in manifest")

    glossary_id = _import_glossary(session, manifest.glossary) if manifest.glossary else None
    dataset = ResearchDataset(
        name=manifest.name,
        version=manifest.version,
        kind=manifest.kind,
        hosted_use_permitted=manifest.hosted_use_permitted,
        glossary_id=glossary_id,
    )
    session.add(dataset)
    session.flush()

    for spec in manifest.samples:
        sample = ResearchSample(
            dataset_id=dataset.id,
            **spec.model_dump(exclude={"variants", "gold_lines", "gold_labels"}),
        )
        session.add(sample)
        session.flush()
        variants: dict[str, SampleVariant] = {}
        for cond, vspec in spec.variants.items():
            if cond not in CONDITION_AXES:
                raise DatasetImportError(f"{spec.source_doc_ref}: unknown condition {cond!r}")
            where = f"{spec.source_doc_ref}/{cond}"
            body = _read_text(directory, vspec, where)
            digest = sha256_text(body)
            if vspec.sha256 and vspec.sha256 != digest:
                raise DatasetImportError(f"{where}: text sha256 mismatch")
            language, terminology = CONDITION_AXES[cond]
            variant = SampleVariant(
                sample_id=sample.id,
                condition=cond,
                language=language,
                terminology=terminology,
                text=body,
                text_sha256=digest,
                **vspec.model_dump(
                    include={
                        "construction_method",
                        "substitution_log",
                        "substitution_count",
                        "segment_language_map",
                        "invariants_passed",
                        "verified_by",
                        "verified_at",
                    }
                ),
            )
            session.add(variant)
            variants[cond] = variant
        session.flush()
        for gl in spec.gold_lines:
            session.add(GoldLine(sample_id=sample.id, **gl.model_dump()))
        for lab in spec.gold_labels:
            data = lab.model_dump(exclude={"condition"})
            variant_id = None
            if lab.condition is not None:
                if lab.condition not in variants:
                    raise DatasetImportError(
                        f"{spec.source_doc_ref}: label for missing condition {lab.condition}"
                    )
                variant_id = variants[lab.condition].id
            session.add(GoldLabel(sample_id=sample.id, sample_variant_id=variant_id, **data))
    session.flush()
    return dataset


def _import_glossary(session: Session, spec: GlossarySpec) -> Any:
    glossary = Glossary(name=spec.name, version=spec.version)
    session.add(glossary)
    session.flush()
    for term in spec.terms:
        session.add(GlossaryTerm(glossary_id=glossary.id, **term.model_dump()))
    session.flush()
    glossary.sha256 = glossary_sha256(session, glossary.id)
    return glossary.id


def glossary_sha256(session: Session, glossary_id: Any) -> str:
    rows = session.scalars(
        select(GlossaryTerm)
        .where(GlossaryTerm.glossary_id == glossary_id)
        .order_by(GlossaryTerm.concept_key, GlossaryTerm.language)
    )
    return sha256_json(
        [
            [
                t.concept_key,
                t.language,
                t.standard_form,
                t.variant_form,
                sorted(t.field_scope or []),
                t.category,
                t.status,
            ]
            for t in rows
        ]
    )


# --- validation ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    sample_ref: str | None = None


@dataclass
class FieldAgreement:
    n: int = 0
    agreed: int = 0
    kappa: float | None = None

    @property
    def percent(self) -> float:
        return self.agreed / self.n if self.n else 0.0


@dataclass
class ValidationReport:
    issues: list[Issue] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    agreement: dict[str, FieldAgreement] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.issues


def _heads(labels: Sequence[GoldLabel]) -> dict[tuple[str, Any, str, str], GoldLabel]:
    """Latest non-superseded label per (role, variant, field, line) for roles A and B."""
    superseded = {lab.supersedes_id for lab in labels if lab.supersedes_id}
    heads: dict[tuple[str, Any, str, str], GoldLabel] = {}
    for lab in sorted(labels, key=lambda x: (x.created_at, x.id)):
        if lab.role not in ("A", "B") or lab.id in superseded:
            continue
        heads[(lab.role, lab.sample_variant_id, lab.field_name, lab.line_key)] = lab
    return heads


def _label_value(lab: GoldLabel) -> str:
    return NOT_PRESENT if lab.flag == "not_present" else f"{lab.flag}:{lab.canonical_value}"


def compute_agreement(
    labels: Sequence[GoldLabel], kappa_fn: KappaFn | None = None
) -> tuple[dict[str, FieldAgreement], list[tuple[Any, str, str, str]]]:
    """Percent agreement per field on canonical values (A vs B).

    Returns (stats, unpaired keys). kappa is computed by `kappa_fn` (evaluation module) only for
    CATEGORICAL_FIELDS; this module does not implement it.
    """
    by_sample: dict[Any, list[GoldLabel]] = defaultdict(list)
    for lab in labels:
        by_sample[lab.sample_id].append(lab)
    stats: dict[str, FieldAgreement] = defaultdict(FieldAgreement)
    pairs: dict[str, tuple[list[str], list[str]]] = defaultdict(lambda: ([], []))
    unpaired: list[tuple[Any, str, str, str]] = []
    for sample_id, group in by_sample.items():
        heads = _heads(group)
        keys = {k[1:] for k in heads}
        for variant_id, fname, lkey in sorted(keys, key=str):
            a = heads.get(("A", variant_id, fname, lkey))
            b = heads.get(("B", variant_id, fname, lkey))
            if a is None or b is None:
                unpaired.append((sample_id, "B" if b is None else "A", fname, lkey))
                continue
            st = stats[fname]
            st.n += 1
            st.agreed += int(_label_value(a) == _label_value(b))
            pairs[fname][0].append(_label_value(a))
            pairs[fname][1].append(_label_value(b))
    if kappa_fn is not None:
        for fname in CATEGORICAL_FIELDS:
            if fname in pairs:
                stats[fname].kappa = kappa_fn(*pairs[fname])
    return dict(stats), unpaired


def _overlap_issues(session: Session, dataset: ResearchDataset) -> list[Issue]:
    other = {"final": "pilot", "pilot": "final"}.get(dataset.kind)
    if other is None:
        return []
    mine = aliased(ResearchSample)
    theirs = aliased(ResearchSample)
    their_ds = aliased(ResearchDataset)
    rows = session.execute(
        select(mine.source_doc_ref, theirs.source_doc_ref, their_ds.name)
        .join(theirs, (mine.source_doc_group == theirs.source_doc_group))
        .join(their_ds, their_ds.id == theirs.dataset_id)
        .where(mine.dataset_id == dataset.id, their_ds.kind == other)
        .union(
            select(mine.source_doc_ref, theirs.source_doc_ref, their_ds.name)
            .join(
                theirs,
                (mine.source_file_sha256 == theirs.source_file_sha256)
                & mine.source_file_sha256.is_not(None),
            )
            .join(their_ds, their_ds.id == theirs.dataset_id)
            .where(mine.dataset_id == dataset.id, their_ds.kind == other)
        )
    ).all()
    return [
        Issue(
            "pilot_final_overlap",
            f"shares source document/group with {other} dataset {name} ({theirs_ref})",
            ref,
        )
        for ref, theirs_ref, name in rows
    ]


def validate_dataset(
    session: Session,
    dataset_id: Any,
    *,
    expected_counts: dict[str, int] | None = None,
    kappa_fn: KappaFn | None = None,
) -> ValidationReport:
    """Completeness and provenance rules (BP-10, RESEARCH_DESIGN 15.1). Pure read."""
    dataset = session.get(ResearchDataset, dataset_id)
    if dataset is None:
        raise NotFoundError("dataset not found")
    report = ValidationReport()
    samples = list(
        session.scalars(
            select(ResearchSample)
            .where(ResearchSample.dataset_id == dataset_id)
            .order_by(ResearchSample.source_doc_ref)
        )
    )
    if not samples:
        report.issues.append(Issue("empty_dataset", "dataset has no samples"))
    for s in samples:
        report.counts[s.doc_type] = report.counts.get(s.doc_type, 0) + 1
    want = expected_counts if expected_counts is not None else DEFAULT_COUNTS.get(dataset.kind)
    if want is not None:
        for doc_type, n in want.items():
            if report.counts.get(doc_type, 0) != n:
                report.issues.append(
                    Issue(
                        "wrong_count",
                        f"{doc_type}: expected {n}, found {report.counts.get(doc_type, 0)}",
                    )
                )

    for s in samples:
        ref = s.source_doc_ref
        if not s.license_note.strip():
            report.issues.append(Issue("no_provenance", "license_note is empty", ref))
        if not s.source_doc_group.strip():
            report.issues.append(Issue("no_source_group", "source_doc_group is empty", ref))
        variants = list(
            session.scalars(select(SampleVariant).where(SampleVariant.sample_id == s.id))
        )
        present = {v.condition for v in variants}
        for cond in CONDITIONS:
            if cond not in present:
                report.issues.append(Issue("missing_condition", f"missing {cond}", ref))
        for v in variants:
            if not v.text.strip():
                report.issues.append(Issue("empty_text", f"{v.condition} text is empty", ref))
            if not v.verified_by or v.verified_at is None:
                report.issues.append(Issue("text_not_verified", f"{v.condition} not verified", ref))
            if v.invariants_passed is False:
                report.issues.append(Issue("invariants_failed", f"{v.condition} invariants", ref))
        if s.doc_type == "boq":
            n_lines = session.scalar(
                select(func.count()).select_from(GoldLine).where(GoldLine.sample_id == s.id)
            )
            if not n_lines:
                report.issues.append(Issue("no_gold_lines", "BoQ sample has no gold lines", ref))

    labels = list(
        session.scalars(
            select(GoldLabel)
            .join(ResearchSample, ResearchSample.id == GoldLabel.sample_id)
            .where(ResearchSample.dataset_id == dataset_id)
        )
    )
    report.agreement, unpaired = compute_agreement(labels, kappa_fn)
    by_ref = {s.id: s.source_doc_ref for s in samples}
    for sample_id, missing_role, fname, lkey in unpaired:
        report.issues.append(
            Issue(
                "missing_annotator",
                f"no label from annotator {missing_role} for {fname}{'/' + lkey if lkey else ''}",
                by_ref.get(sample_id),
            )
        )
    labelled = {lab.sample_id for lab in labels}
    for s in samples:
        if s.id not in labelled:
            report.issues.append(
                Issue("no_gold_labels", "no gold labels (A and B missing)", s.source_doc_ref)
            )
    report.issues.extend(_overlap_issues(session, dataset))
    return report


def load_variant_refs(session: Session, dataset_id: Any) -> list[VariantRef]:
    rows = session.execute(
        select(
            SampleVariant.id,
            ResearchSample.source_doc_ref,
            ResearchSample.doc_type,
            SampleVariant.condition,
        )
        .join(ResearchSample, ResearchSample.id == SampleVariant.sample_id)
        .where(ResearchSample.dataset_id == dataset_id)
    ).all()
    return [VariantRef(vid, ref, dt, cond) for vid, ref, dt, cond in rows]


# --- hashing and freezing -----------------------------------------------------------------


def dataset_content_hash(session: Session, dataset_id: Any) -> str:
    """Manifest hash: sample refs, groups, condition text hashes and construction methods."""
    samples = session.scalars(
        select(ResearchSample)
        .where(ResearchSample.dataset_id == dataset_id)
        .order_by(ResearchSample.source_doc_ref)
    ).all()
    out = []
    for s in samples:
        vs = session.scalars(select(SampleVariant).where(SampleVariant.sample_id == s.id)).all()
        out.append(
            [
                s.source_doc_ref,
                s.doc_type,
                s.source_doc_group,
                sorted([v.condition, v.text_sha256, v.construction_method] for v in vs),
            ]
        )
    return sha256_json(out)


def gold_set_sha256(session: Session, dataset_id: Any) -> str:
    """Hash of all gold labels (resolved by identity, not creation time)."""
    rows = session.execute(
        select(
            ResearchSample.source_doc_ref,
            SampleVariant.condition,
            GoldLabel.field_name,
            GoldLabel.line_key,
            GoldLabel.role,
            GoldLabel.annotator,
            GoldLabel.flag,
            GoldLabel.canonical_value,
        )
        .select_from(GoldLabel)
        .join(ResearchSample, ResearchSample.id == GoldLabel.sample_id)
        .outerjoin(SampleVariant, SampleVariant.id == GoldLabel.sample_variant_id)
        .where(ResearchSample.dataset_id == dataset_id)
    ).all()
    return sha256_json(sorted([str(x) if x is not None else None for x in r] for r in rows))


def freeze_dataset(
    session: Session,
    dataset_id: Any,
    *,
    expected_counts: dict[str, int] | None = None,
    kappa_fn: KappaFn | None = None,
) -> ResearchDataset:
    """Validate then freeze: stores content_hash and frozen_at (server time). Caller commits."""
    dataset = session.get(ResearchDataset, dataset_id)
    if dataset is None:
        raise NotFoundError("dataset not found")
    if dataset.frozen_at is not None:
        return dataset
    report = validate_dataset(
        session, dataset_id, expected_counts=expected_counts, kappa_fn=kappa_fn
    )
    if not report.ok:
        raise DatasetValidationError(
            "dataset is not valid; refusing to freeze",
            details=[f"{i.code}: {i.message} [{i.sample_ref}]" for i in report.issues],
        )
    digest = dataset_content_hash(session, dataset_id)
    session.execute(
        update(ResearchDataset)
        .where(ResearchDataset.id == dataset_id)
        .values(content_hash=digest, frozen_at=func.now())
    )
    session.flush()
    session.refresh(dataset)
    return dataset
