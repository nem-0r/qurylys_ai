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

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator, model_validator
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
from qurylys.research.coverage import (
    CoverageRules,
    SampleCoverage,
    coverage_issues,
    coverage_rows,
)
from qurylys.research.errors import DatasetImportError, DatasetValidationError, NotFoundError
from qurylys.research.gold import (
    CATEGORICAL_FIELDS,
    MIN_KAPPA,
    MIN_PERCENT_AGREEMENT,
    NOT_PRESENT_FLAG,
    AgreementSnapshot,
    SampleGold,
    adjudication_start,
    agreement_snapshot,
    cohen_kappa,
    gold_unit_issues,
    invariant_issues,
    resolve_labels,
    span_issues,
)
from qurylys.research.hashing import sha256_json, sha256_text
from qurylys.research.invariants import (
    VARIANT_LANGUAGES,
    VARIANT_OF,
    GlossaryFormView,
    GlossaryPair,
    GlossaryTermView,
    SourceDoc,
    glossary_normaliser_issues,
    glossary_term_issues,
    numeric_token_issues,
    source_document_issues,
    strict_substitution_issues,
    substitution_issues,
)
from qurylys.research.plan import VariantRef
from qurylys.research.protocol import (
    PRODUCT_DEFAULT,
    ProtocolProfile,
    get_profile,
    gold_structure_issues,
)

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
# Dataset kinds whose freeze enforces the RD 7 agreement thresholds (synthetic stands in for
# final in software tests). Pilot is where guidelines and agreement are tried out (RD 14).
THRESHOLD_KINDS = ("final", "synthetic")

KappaFn = Callable[[Sequence[str], Sequence[str]], float | None]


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
    supporting_span: str | None = None
    span_char_start: int | None = None
    span_char_end: int | None = None

    @field_validator("supporting_span")
    @classmethod
    def _span_nfc(cls, v: str | None) -> str | None:
        return None if v is None else _nfc(v)

    @model_validator(mode="after")
    def _offsets_pair(self) -> "GoldLabelSpec":
        start, end = self.span_char_start, self.span_char_end
        if (start is None) != (end is None):
            raise ValueError("span_char_start and span_char_end must be given together")
        if start is not None and end is not None:
            if self.supporting_span is None:
                raise ValueError("span offsets require supporting_span")
            if start < 0 or end <= start:
                raise ValueError("span offsets must satisfy 0 <= start < end")
        return self


class SampleSpec(_Strict):
    source_doc_ref: str
    source_doc_group: str
    source_project: str | None = None
    template_id: str | None = None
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
    coverage_rules: CoverageRules | None = None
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
        coverage_rules=(manifest.coverage_rules.model_dump() if manifest.coverage_rules else None),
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


def glossary_full_sha256(session: Session, glossary_id: Any) -> str:
    """Hash of the complete glossary content, including the evidence and validity ratings
    (attestation, valid_a, valid_b) that ``glossary_sha256`` leaves out. Recorded in freeze
    manifests that carry a protocol block, so a rating or attestation edit after freeze is
    detected. ``glossary_sha256`` itself is unchanged (stored hashes stay valid)."""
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
                t.attestation,
                t.valid_a,
                t.valid_b,
            ]
            for t in rows
        ]
    )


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
    # Computed checks whose profile severity is "warn": reported, never blocking.
    warnings: list[Issue] = field(default_factory=list)
    profile_id: str = PRODUCT_DEFAULT.id

    @property
    def ok(self) -> bool:
        return not self.issues


def agreement_snapshots(
    labels: Sequence[GoldLabel],
) -> tuple[datetime | None, dict[Any, AgreementSnapshot]]:
    """(adjudication start, per-sample pre-adjudication A/B snapshot) of a whole dataset.

    Inter-annotator agreement reports the independent labelling (thesis A7): A/B labels added or
    revised after the dataset's first adjudicator label do not count (``agreement_snapshot``)."""
    start = adjudication_start(labels)
    by_sample: dict[Any, list[GoldLabel]] = defaultdict(list)
    for lab in labels:
        by_sample[lab.sample_id].append(lab)
    return start, {sid: agreement_snapshot(group, start) for sid, group in by_sample.items()}


def _label_value(lab: GoldLabel) -> str:
    return NOT_PRESENT if lab.flag == "not_present" else f"{lab.flag}:{lab.canonical_value}"


def compute_agreement(
    labels: Sequence[GoldLabel], kappa_fn: KappaFn | None = None
) -> tuple[dict[str, FieldAgreement], list[tuple[Any, str, str, str]]]:
    """Percent agreement per field on canonical values (A vs B).

    Returns (stats, unpaired keys). Cohen's kappa (default `cohen_kappa`) is computed for
    CATEGORICAL_FIELDS and for the NOT_PRESENT decision over all units (RD 7). Labels are the
    pre-adjudication snapshot (``agreement_snapshots``); with no adjudicator label in the
    dataset that is the latest non-superseded A/B label per unit.
    """
    kappa = kappa_fn if kappa_fn is not None else cohen_kappa
    _, snapshots = agreement_snapshots(labels)
    stats: dict[str, FieldAgreement] = defaultdict(FieldAgreement)
    pairs: dict[str, tuple[list[str], list[str]]] = defaultdict(lambda: ([], []))
    unpaired: list[tuple[Any, str, str, str]] = []
    for sample_id, snap in snapshots.items():
        heads = snap.heads
        keys = {k[1] for k in heads}
        for unit in sorted(keys, key=str):
            _, fname, lkey = unit
            a = heads.get(("A", unit))
            b = heads.get(("B", unit))
            if a is None or b is None:
                unpaired.append((sample_id, "B" if b is None else "A", fname, lkey))
                continue
            if unit in snap.excluded:
                continue
            st = stats[fname]
            st.n += 1
            st.agreed += int(_label_value(a) == _label_value(b))
            pairs[fname][0].append(_label_value(a))
            pairs[fname][1].append(_label_value(b))
            np_st = stats[NOT_PRESENT_FLAG]
            fa, fb = a.flag == "not_present", b.flag == "not_present"
            np_st.n += 1
            np_st.agreed += int(fa == fb)
            pairs[NOT_PRESENT_FLAG][0].append(str(fa))
            pairs[NOT_PRESENT_FLAG][1].append(str(fb))
    for fname in (*CATEGORICAL_FIELDS, NOT_PRESENT_FLAG):
        if fname in pairs:
            stats[fname].kappa = kappa(*pairs[fname])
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
    profile: ProtocolProfile | str | None = None,
) -> ValidationReport:
    """Completeness and provenance rules (BP-10, RESEARCH_DESIGN 15.1). Pure read.

    ``profile`` (default product_default) drives the required gold fields, the BoQ gold-line
    count and the severity of the computed invariants (``research.protocol``)."""
    prof = get_profile(profile)
    dataset = session.get(ResearchDataset, dataset_id)
    if dataset is None:
        raise NotFoundError("dataset not found")
    report = ValidationReport(profile_id=prof.id)

    def add(severity: str, issue: Issue) -> None:
        if severity == "error":
            report.issues.append(issue)
        elif severity == "warn":
            report.warnings.append(issue)

    samples = list(
        session.scalars(
            select(ResearchSample)
            .where(ResearchSample.dataset_id == dataset_id)
            .order_by(ResearchSample.source_doc_ref)
        )
    )
    if not samples:
        report.issues.append(Issue("empty_dataset", "dataset has no samples"))
    glossary_pairs: list[GlossaryPair] | None = None  # loaded on first strict log check
    for s in samples:
        report.counts[s.doc_type] = report.counts.get(s.doc_type, 0) + 1
    if expected_counts is not None:
        want: dict[str, int] | None = expected_counts
    elif prof is PRODUCT_DEFAULT:
        want = DEFAULT_COUNTS.get(dataset.kind)
    else:
        want = prof.expected_counts(dataset.kind)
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
            if sha256_text(v.text) != v.text_sha256:
                report.issues.append(
                    Issue("text_hash_mismatch", f"{v.condition} text_sha256 is stale", ref)
                )
            if not v.verified_by or v.verified_at is None:
                report.issues.append(Issue("text_not_verified", f"{v.condition} not verified", ref))
            if v.invariants_passed is not True:  # unchecked (None) is not passed (RD 5.1)
                state = "failed" if v.invariants_passed is False else "not checked"
                report.issues.append(
                    Issue("invariants_failed", f"{v.condition} invariants {state}", ref)
                )
        line_keys = [
            gl.line_key
            for gl in session.scalars(
                select(GoldLine).where(GoldLine.sample_id == s.id).order_by(GoldLine.row_order)
            )
        ]
        if s.doc_type == "boq" and not line_keys:
            report.issues.append(Issue("no_gold_lines", "BoQ sample has no gold lines", ref))
        s_labels = list(session.scalars(select(GoldLabel).where(GoldLabel.sample_id == s.id)))
        report.issues.extend(
            Issue(code, msg, ref)
            for code, msg in gold_structure_issues(
                prof, s.doc_type, len(line_keys), [lab.field_name for lab in s_labels]
            )
        )
        texts = {v.condition: v.text for v in variants}
        for msg in numeric_token_issues(texts):
            add(prof.invariants.numeric_tokens_identical, Issue("numeric_tokens_differ", msg, ref))
        by_cond = {v.condition: v for v in variants}
        spans_policy = prof.invariants.substitution_spans_only
        strict_spans = spans_policy == "error"  # thesis_v1
        for var_cond, std_cond in sorted(VARIANT_OF.items()):
            var, std = by_cond.get(var_cond), by_cond.get(std_cond)
            if var is None or std is None:
                continue
            if strict_spans and var.substitution_log is not None:
                if glossary_pairs is None:
                    glossary_pairs = _glossary_pairs(session, dataset)
                msgs = strict_substitution_issues(
                    std.text,
                    var.text,
                    var.substitution_log,
                    languages=VARIANT_LANGUAGES[var_cond],
                    terms=glossary_pairs,
                )
            else:
                msgs = substitution_issues(std.text, var.text, var.substitution_log)
            for msg in msgs:
                add(spans_policy, Issue("substitution_outside_log", f"{var_cond}: {msg}", ref))
            if var.substitution_log is None and var.text != std.text:
                # Under a strict profile a differing VARIANT without a log is an error: the
                # human flag alone cannot show that only glossary spans changed.
                add(
                    spans_policy,  # error under thesis_v1 (was always warn), warn, or off
                    Issue(
                        "substitution_log_absent",
                        f"{var_cond}: differs from {std_cond} but has no substitution_log"
                        + ("" if strict_spans else "; invariant 4 rests on the human flag"),
                        ref,
                    ),
                )
        if s_labels:
            report.issues.extend(
                Issue(code, msg, ref)
                for code, msg in gold_unit_issues(
                    s.doc_type,
                    s_labels,
                    line_keys,
                    {v.id: v.condition for v in variants},
                    required_fields=(
                        None if prof is PRODUCT_DEFAULT else prof.scored_fields(s.doc_type)
                    ),
                )
            )
            base_text = next((v.text for v in variants if v.condition == "RU_STANDARD"), None)
            report.issues.extend(
                Issue(code, msg, ref)
                for code, msg in span_issues(s_labels, {v.id: v.text for v in variants}, base_text)
            )
            units, _ = resolve_labels(s_labels)
            sg = SampleGold(s.id, ref, s.doc_type, units, [(lk, "") for lk in line_keys])
            report.issues.extend(
                Issue("invariant_value_missing", msg, ref) for msg in invariant_issues(sg, variants)
            )

    labels = list(
        session.scalars(
            select(GoldLabel)
            .join(ResearchSample, ResearchSample.id == GoldLabel.sample_id)
            .where(ResearchSample.dataset_id == dataset_id)
        )
    )
    report.agreement, unpaired = compute_agreement(labels, kappa_fn)
    adj_start, snapshots = agreement_snapshots(labels)
    late = sum(snap.late_ignored for snap in snapshots.values())
    tainted = sum(len(snap.excluded) for snap in snapshots.values())
    if adj_start is not None and (late or tainted):
        report.warnings.append(
            Issue(
                "ab_labels_after_adjudication",
                f"{late} A/B label(s) added or revised after adjudication started"
                f" ({adj_start.isoformat()}) are not used for inter-annotator agreement;"
                f" {tainted} unit(s) excluded from agreement because an annotator's first label"
                " followed the unit's adjudication (pre-adjudication snapshot; gold resolution"
                " still uses the latest labels)",
            )
        )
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
    if dataset.kind in THRESHOLD_KINDS:
        for fname, st in sorted(report.agreement.items()):
            if fname != NOT_PRESENT_FLAG and st.n and st.percent < MIN_PERCENT_AGREEMENT:
                report.issues.append(
                    Issue(
                        "agreement_below_threshold",
                        f"{fname}: percent agreement {st.percent:.3f} < {MIN_PERCENT_AGREEMENT}"
                        " (revise guideline, re-label blind)",
                    )
                )
            if st.kappa is not None and st.kappa < MIN_KAPPA:
                report.issues.append(
                    Issue(
                        "agreement_below_threshold",
                        f"{fname}: Cohen's kappa {st.kappa:.3f} < {MIN_KAPPA}",
                    )
                )
    if dataset.kind in THRESHOLD_KINDS:
        rules = CoverageRules.model_validate(dataset.coverage_rules or {})
        report.issues.extend(
            Issue(code, msg, ref) for code, msg, ref in coverage_issues(_coverage(samples), rules)
        )
    report.issues.extend(_overlap_issues(session, dataset))
    for ref, msg in source_document_issues(
        SourceDoc(s.source_doc_ref, s.source_doc_group, s.source_file_sha256) for s in samples
    ):
        add(prof.invariants.distinct_source_documents, Issue("shared_source_document", msg, ref))
    for issue in _glossary_issues(session, dataset, prof):
        add(prof.glossary_severity(dataset.kind), issue)
    return report


def _glossary_pairs(session: Session, dataset: ResearchDataset) -> list[GlossaryPair]:
    """Glossary terms of the dataset (empty without a glossary: every logged pair then fails
    the strict glossary match)."""
    if dataset.glossary_id is None:
        return []
    return [
        GlossaryPair(t.concept_key, t.language, t.standard_form, t.variant_form, t.status)
        for t in session.scalars(
            select(GlossaryTerm).where(GlossaryTerm.glossary_id == dataset.glossary_id)
        )
    ]


def _glossary_issues(
    session: Session, dataset: ResearchDataset, prof: ProtocolProfile
) -> list[Issue]:
    if dataset.glossary_id is None:
        if dataset.kind == "final" and prof.invariants.glossary_required_final:
            return [Issue("glossary_missing", f"{prof.id}: a final dataset needs a glossary")]
        return []
    terms = list(
        session.scalars(select(GlossaryTerm).where(GlossaryTerm.glossary_id == dataset.glossary_id))
    )
    out = [
        Issue("glossary_invalid", msg)
        for msg in glossary_term_issues(
            GlossaryTermView(
                t.concept_key, t.language, t.attestation, t.valid_a, t.valid_b, t.status
            )
            for t in terms
        )
    ]
    # value terms (units, ...) must normalise the way the glossary says (protocol A6/A7)
    out += [
        Issue("glossary_normaliser", msg)
        for msg in glossary_normaliser_issues(
            GlossaryFormView(
                t.concept_key, t.language, t.standard_form, t.variant_form, t.category, t.status
            )
            for t in terms
        )
    ]
    return out


def profile_dataset_issues(
    session: Session, dataset_id: Any, profile: ProtocolProfile | str | None
) -> list[Issue]:
    """Structural profile conformance only (no completeness/agreement): BoQ gold-line counts,
    gold fields outside the scored set and shared source documents at error severity. Used
    when a run is created, so even a pilot run never scores a field the profile excludes."""
    prof = get_profile(profile)
    out: list[Issue] = []
    samples = list(
        session.scalars(
            select(ResearchSample)
            .where(ResearchSample.dataset_id == dataset_id)
            .order_by(ResearchSample.source_doc_ref)
        )
    )
    for s in samples:
        n_lines = len(list(session.scalars(select(GoldLine.id).where(GoldLine.sample_id == s.id))))
        fields = list(
            session.scalars(select(GoldLabel.field_name).where(GoldLabel.sample_id == s.id))
        )
        out += [
            Issue(code, msg, s.source_doc_ref)
            for code, msg in gold_structure_issues(prof, s.doc_type, n_lines, fields)
        ]
    if prof.invariants.distinct_source_documents == "error":
        out += [
            Issue("shared_source_document", msg, ref)
            for ref, msg in source_document_issues(
                SourceDoc(s.source_doc_ref, s.source_doc_group, s.source_file_sha256)
                for s in samples
            )
        ]
    return out


def _coverage(samples: Sequence[ResearchSample]) -> list[SampleCoverage]:
    return [
        SampleCoverage(s.source_doc_ref, s.doc_type, s.source_project, s.template_id)
        for s in samples
    ]


def dataset_coverage(session: Session, dataset_id: Any) -> list[dict[str, Any]]:
    """Excerpt counts per (doc_type, source_project, template_id) for the CLI report."""
    samples = session.scalars(
        select(ResearchSample)
        .where(ResearchSample.dataset_id == dataset_id)
        .order_by(ResearchSample.source_doc_ref)
    )
    return coverage_rows(_coverage(list(samples)))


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
    out: list[Any] = []
    for s in samples:
        vs = session.scalars(select(SampleVariant).where(SampleVariant.sample_id == s.id)).all()
        entry: list[Any] = [
            s.source_doc_ref,
            s.doc_type,
            s.source_doc_group,
            # text hash recomputed from the stored text, never the stored digest
            sorted([v.condition, sha256_text(v.text), v.construction_method] for v in vs),
        ]
        if s.source_project is not None or s.template_id is not None:
            # coverage identity joins the hash only when present (pre-0015 hashes unchanged)
            entry.append([s.source_project, s.template_id])
        out.append(entry)
    rules = session.scalar(
        select(ResearchDataset.coverage_rules).where(ResearchDataset.id == dataset_id)
    )
    return sha256_json(out if rules is None else {"samples": out, "coverage_rules": rules})


def freeze_dataset(
    session: Session,
    dataset_id: Any,
    *,
    expected_counts: dict[str, int] | None = None,
    kappa_fn: KappaFn | None = None,
    profile: ProtocolProfile | str | None = None,
) -> ResearchDataset:
    """Validate (under ``profile``, default product_default) then freeze: stores content_hash
    and frozen_at (server time). Caller commits. The profile is not stored on the dataset (no
    column); the config freeze re-validates the bound dataset under the config's profile."""
    # Lock FIRST (#8): child writers take FOR SHARE on the dataset in their triggers, so nothing
    # can change between the validation/hash reads below and the frozen_at write.
    dataset = session.get(ResearchDataset, dataset_id, with_for_update=True)
    if dataset is None:
        raise NotFoundError("dataset not found")
    if dataset.frozen_at is not None:
        return dataset
    report = validate_dataset(
        session, dataset_id, expected_counts=expected_counts, kappa_fn=kappa_fn, profile=profile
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
