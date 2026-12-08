"""Versioned, schema-validated research protocol profiles (D1, var/goal_audit/PLAN.md).

A profile fixes what a Path A experiment *is*: which excerpts, conditions, fields and BoQ rows
are scored, how many repetitions and bootstrap resamples, which inference is primary, and how
strictly the dataset invariants are enforced. It is selected once, at config freeze, and the
freeze manifest records ``{"id", "version", "sha256", "content"}`` so a later run, scoring or
analysis can neither silently switch profile nor edit one in place (the content hash changes).

Two profiles are registered:

``thesis_v1``
    The SUBMITTED Assignment 7 protocol, exactly: 30 final excerpts (15 contract + 15 BoQ) from
    30 distinct source documents, 5 separate pilot excerpts, 6 conditions (RU/KZ/MIXED x
    STANDARD/VARIANT), 3 runs, temperature 0, six contract fields (``currency`` is NOT scored:
    the unchanged output schema may still request it, its raw value stays in the immutable raw
    output and is exploratory only), exactly ONE BoQ item row per excerpt with six fields,
    primary effects with UNADJUSTED 95 % percentile CIs from a B = 2000 document-level paired
    bootstrap (Holm only as an exploratory secondary output), sensitivity analyses EXCL_INFRA
    and BoQ without ``description``. Computed dataset invariants block a final freeze.

``product_default``
    Current product behaviour, unchanged: seven contract fields (incl. ``currency``), at least
    one gold BoQ line (RD D20 documents 5-10 lines per excerpt; this was never enforced by code
    and is still not enforced, so behaviour is identical), Holm as the primary decision, the
    additive local experiment E2 allowed. Computed invariants are reported as warnings only.

Field names are the code's names (``evaluation.models``): ``contract_number``,
``contract_date``, ``customer``, ``contractor``, ``total_amount``, ``completion_deadline``;
BoQ ``item_code``, ``description``, ``unit``, ``quantity``, ``unit_price``, ``line_total``.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from qurylys.db.research_models import CONDITIONS as DB_CONDITIONS
from qurylys.evaluation.models import BOQ_ALL_FIELDS, CONTRACT_FIELDS
from qurylys.research.hashing import sha256_json

Severity = Literal["error", "warn", "off"]
DEFAULT_PROFILE_ID = "product_default"
THESIS_PROFILE_ID = "thesis_v1"


class DocCounts(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    contract: int = Field(ge=0)
    boq: int = Field(ge=0)

    @property
    def total(self) -> int:
        return self.contract + self.boq

    def as_dict(self) -> dict[str, int]:
        return {"contract": self.contract, "boq": self.boq}


class InvariantPolicy(BaseModel):
    """Severity of each computed dataset check. ``error`` blocks validation/freeze, ``warn`` is
    reported (``ValidationReport.warnings``) but does not block, ``off`` skips the check.

    ``glossary_final`` applies to datasets of kind ``final``; ``glossary_other`` to pilot and
    synthetic datasets (they may only warn, D1 item 2e)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    distinct_source_documents: Severity
    numeric_tokens_identical: Severity
    substitution_spans_only: Severity
    glossary_final: Severity
    glossary_other: Severity
    glossary_required_final: bool


class ProtocolProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1)
    version: int = Field(ge=1)
    title: str
    status: Literal["thesis", "product"]
    path: Literal["A"] = "A"
    conditions: tuple[str, ...]
    counts: dict[Literal["final", "pilot"], DocCounts]
    repetitions: int | None = Field(default=None, ge=1)  # None = not enforced
    temperature: float | None = None  # None = not enforced (params still need it explicitly)
    bootstrap_resamples: int | None = Field(default=None, ge=1)
    contract_fields: tuple[str, ...]
    # Requested by the output schema but never scored under this profile (exploratory only).
    exploratory_contract_fields: tuple[str, ...] = ()
    boq_fields: tuple[str, ...]
    boq_gold_lines_min: int = Field(ge=1)
    boq_gold_lines_max: int | None = Field(default=None, ge=1)
    # Documented target only; recorded for transparency, never enforced by this profile.
    boq_gold_lines_documented: tuple[int, int] | None = None
    primary_ci: Literal["unadjusted_percentile_95"] = "unadjusted_percentile_95"
    primary_decision: Literal["holm", "unadjusted_ci"]
    holm: Literal["primary", "exploratory_secondary"]
    sensitivity_analyses: tuple[str, ...]
    extra_experiments: tuple[str, ...] = ()
    invariants: InvariantPolicy
    notes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _consistent(self) -> ProtocolProfile:
        if set(self.conditions) != set(DB_CONDITIONS) or len(self.conditions) != 6:
            raise ValueError(f"conditions must be exactly the six {DB_CONDITIONS}")
        unknown = set(self.contract_fields) - set(CONTRACT_FIELDS)
        unknown |= set(self.exploratory_contract_fields) - set(CONTRACT_FIELDS)
        unknown |= set(self.boq_fields) - set(BOQ_ALL_FIELDS)
        if unknown:
            raise ValueError(f"unknown field names {sorted(unknown)}")
        if set(self.contract_fields) & set(self.exploratory_contract_fields):
            raise ValueError("a field cannot be both scored and exploratory")
        if not self.contract_fields or not self.boq_fields:
            raise ValueError("scored field sets must not be empty")
        if (
            self.boq_gold_lines_max is not None
            and self.boq_gold_lines_max < self.boq_gold_lines_min
        ):
            raise ValueError("boq_gold_lines_max < boq_gold_lines_min")
        if self.primary_decision == "holm" and self.holm != "primary":
            raise ValueError("a Holm primary decision needs holm='primary'")
        if self.primary_decision == "unadjusted_ci" and self.holm == "primary":
            raise ValueError("an unadjusted primary decision cannot make Holm primary")
        return self

    # --- derived ----------------------------------------------------------------------------

    def content(self) -> dict[str, Any]:
        return self.model_dump(mode="json")

    @property
    def sha256(self) -> str:
        return sha256_json(self.content())

    def manifest_block(self) -> dict[str, Any]:
        """What the freeze manifest records: id, version, content hash and full content."""
        return {
            "id": self.id,
            "version": self.version,
            "sha256": self.sha256,
            "content": self.content(),
        }

    def scored_fields(self, doc_type: str) -> tuple[str, ...]:
        if doc_type == "contract":
            return self.contract_fields
        if doc_type == "boq":
            return self.boq_fields
        raise ValueError(f"unknown doc_type {doc_type!r}")

    def expected_counts(self, dataset_kind: str) -> dict[str, int] | None:
        """Per doc type counts for a dataset kind (final / pilot); None for synthetic, whose
        size is free (as before). A thesis final RUN still needs the 540 planned calls."""
        counts = self.counts.get(dataset_kind)  # type: ignore[call-overload]
        return None if counts is None else counts.as_dict()

    def planned_calls(self, run_kind: str) -> int | None:
        """Excerpts x 6 conditions x repetitions (thesis_v1 final: 30 x 6 x 3 = 540)."""
        counts = self.counts.get(run_kind)  # type: ignore[call-overload]
        if counts is None or self.repetitions is None:
            return None
        return int(counts.total) * len(self.conditions) * self.repetitions

    def glossary_severity(self, dataset_kind: str) -> Severity:
        return (
            self.invariants.glossary_final
            if dataset_kind == "final"
            else self.invariants.glossary_other
        )


_SIX_CONDITIONS = tuple(DB_CONDITIONS)

THESIS_V1 = ProtocolProfile(
    id=THESIS_PROFILE_ID,
    version=1,
    title="Assignment 7 submitted protocol (thesis, confirmatory)",
    status="thesis",
    conditions=_SIX_CONDITIONS,
    counts={"final": DocCounts(contract=15, boq=15), "pilot": DocCounts(contract=2, boq=3)},
    repetitions=3,
    temperature=0.0,
    bootstrap_resamples=2000,
    contract_fields=(
        "contract_number",
        "contract_date",
        "customer",
        "contractor",
        "total_amount",
        "completion_deadline",
    ),
    exploratory_contract_fields=("currency",),
    boq_fields=("item_code", "description", "unit", "quantity", "unit_price", "line_total"),
    boq_gold_lines_min=1,
    boq_gold_lines_max=1,
    primary_decision="unadjusted_ci",
    holm="exploratory_secondary",
    sensitivity_analyses=("EXCL_INFRA", "BOQ_WITHOUT_DESCRIPTION"),
    extra_experiments=(),
    invariants=InvariantPolicy(
        distinct_source_documents="error",
        numeric_tokens_identical="error",
        substitution_spans_only="error",
        glossary_final="error",
        glossary_other="warn",
        glossary_required_final=True,
    ),
    notes=(
        "currency may be requested by the unchanged output schema; it has no gold and is "
        "never scored under thesis_v1 (exploratory only, raw outputs are kept)",
        "each BoQ excerpt must contain exactly one item row; extra predicted rows are "
        "reported in boq_spurious_lines.csv",
        "Holm-adjusted p-values may be computed but are an exploratory secondary output",
        "E2 (local model) and other product extras are exploratory and outside thesis_v1",
    ),
)

PRODUCT_DEFAULT = ProtocolProfile(
    id=DEFAULT_PROFILE_ID,
    version=1,
    title="Current product behaviour (exploratory relative to the thesis protocol)",
    status="product",
    conditions=_SIX_CONDITIONS,
    counts={"final": DocCounts(contract=15, boq=15), "pilot": DocCounts(contract=2, boq=3)},
    repetitions=None,
    temperature=None,
    bootstrap_resamples=None,
    contract_fields=CONTRACT_FIELDS,
    exploratory_contract_fields=(),
    boq_fields=BOQ_ALL_FIELDS,
    boq_gold_lines_min=1,
    boq_gold_lines_max=None,
    boq_gold_lines_documented=(5, 10),
    primary_decision="holm",
    holm="primary",
    sensitivity_analyses=("EXCL_INFRA", "BOQ_WITHOUT_DESCRIPTION"),
    extra_experiments=("E2_local_model",),
    invariants=InvariantPolicy(
        distinct_source_documents="warn",
        numeric_tokens_identical="warn",
        substitution_spans_only="warn",
        glossary_final="warn",
        glossary_other="warn",
        glossary_required_final=False,
    ),
    notes=("5-10 BoQ lines per excerpt is documented (RD D20) but not enforced",),
)

PROFILES: Mapping[str, ProtocolProfile] = {p.id: p for p in (THESIS_V1, PRODUCT_DEFAULT)}


class UnknownProfileError(ValueError):
    pass


def get_profile(profile: ProtocolProfile | str | None = None) -> ProtocolProfile:
    """Resolve an id (or None = product_default) to the registered profile."""
    if isinstance(profile, ProtocolProfile):
        return profile
    key = DEFAULT_PROFILE_ID if profile is None else profile
    try:
        return PROFILES[key]
    except KeyError as exc:
        raise UnknownProfileError(
            f"unknown protocol profile {key!r}; known: {sorted(PROFILES)}"
        ) from exc


def profile_from_manifest(manifest: Mapping[str, Any] | None) -> ProtocolProfile:
    """The profile a frozen config was frozen under. Legacy manifests (no ``protocol`` key)
    are product_default. A recorded block whose content hash no longer matches the registered
    profile is refused: the profile was edited after the freeze."""
    block = (manifest or {}).get("protocol")
    if not block:
        return PRODUCT_DEFAULT
    profile = get_profile(block.get("id"))
    if block.get("sha256") != profile.sha256 or block.get("version") != profile.version:
        raise UnknownProfileError(
            f"protocol profile {profile.id!r} changed since freeze "
            f"(frozen sha256 {str(block.get('sha256'))[:12]}, now {profile.sha256[:12]})"
        )
    return profile


# A DRAFT config records the profile it is meant for in ``params["protocol_profile"]`` (no
# column without a migration). It never reaches the model invocation (research.invocation
# builds ModelConfig from named keys only) and is part of the hashed params at freeze.
PROFILE_PARAM_KEY = "protocol_profile"
PROFILE_REQUIRED_FOR_FINAL = "protocol_profile_required_for_final"


class ProfileRequiredError(ValueError):
    """A config bound to a FINAL dataset must name its protocol profile explicitly."""


def draft_profile_id(config: Any) -> str | None:
    """Profile id requested for a config in ``params["protocol_profile"]`` (None if absent)."""
    params = getattr(config, "params", None)
    value = params.get(PROFILE_PARAM_KEY) if isinstance(params, Mapping) else None
    return value if isinstance(value, str) else None


def profile_for_config(config: Any) -> ProtocolProfile:
    """Profile of an ``ExperimentConfig``: a frozen config's manifest block (legacy manifests
    without one: product_default); a draft config's requested ``params.protocol_profile``;
    otherwise product_default. Pilot runs of a thesis draft therefore get strict output mode
    and the thesis structural checks before any freeze."""
    manifest = getattr(config, "freeze_manifest", None)
    if manifest:
        return profile_from_manifest(manifest)
    requested = draft_profile_id(config)
    return PRODUCT_DEFAULT if requested is None else get_profile(requested)


def resolve_freeze_profile(
    requested: str | None, draft: str | None, dataset_kind: str | None
) -> ProtocolProfile:
    """Profile to freeze a config under. ``requested`` (freeze input) and ``draft`` (the
    config's ``params.protocol_profile``) are both explicit statements and must agree. With
    neither, a config bound to a FINAL dataset is refused (``ProfileRequiredError``); pilot,
    synthetic and unbound configs keep the previous default, product_default."""
    if requested is not None and draft is not None and requested != draft:
        raise UnknownProfileError(
            f"freeze requests protocol profile {requested!r} but the config was created for "
            f"{draft!r}; derive a new config instead"
        )
    chosen = requested if requested is not None else draft
    if chosen is None:
        if dataset_kind == "final":
            raise ProfileRequiredError(PROFILE_REQUIRED_FOR_FINAL)
        chosen = DEFAULT_PROFILE_ID
    return get_profile(chosen)


def profile_or_fallback(
    config: Any, *, dataset_kind: str | None, warn: Callable[[str], None] | None = None
) -> tuple[ProtocolProfile, str | None]:
    """``profile_for_config`` for pilot/draft paths: an unknown or changed profile falls back
    to product_default with a warning (returned and passed to ``warn``) instead of failing
    with a server error. For a FINAL dataset the error is re-raised: a confirmatory run or
    analysis must never silently change protocol."""
    try:
        return profile_for_config(config), None
    except UnknownProfileError as exc:
        if dataset_kind == "final":
            raise
        msg = f"protocol profile unusable ({exc}); falling back to {DEFAULT_PROFILE_ID}"
        if warn is not None:
            warn(msg)
        return PRODUCT_DEFAULT, msg


def scored_fields(profile: ProtocolProfile | str | None = None) -> dict[str, tuple[str, ...]]:
    """{doc_type: scored primary fields} for the analysis stage (replaces PRIMARY_FIELDS)."""
    p = get_profile(profile)
    return {"contract": p.contract_fields, "boq": p.boq_fields}


# --- config conformance -------------------------------------------------------------------


def _schema_property_names(schema: Any) -> set[str]:
    out: set[str] = set()
    if isinstance(schema, Mapping):
        props = schema.get("properties")
        if isinstance(props, Mapping):
            out |= {str(k) for k in props}
        for value in schema.values():
            out |= _schema_property_names(value)
    elif isinstance(schema, list):
        for value in schema:
            out |= _schema_property_names(value)
    return out


def config_problems(
    profile: ProtocolProfile,
    *,
    path: str,
    repetitions: int,
    bootstrap_resamples: int,
    params: Mapping[str, Any] | None,
    output_schema: Mapping[str, Any] | None,
) -> list[str]:
    """Checks of an experiment config against the profile (empty list = conforms)."""
    out: list[str] = []
    pid = profile.id
    if path != profile.path:
        out.append(f"{pid}: path must be {profile.path}, got {path}")
    if profile.repetitions is not None and repetitions != profile.repetitions:
        out.append(f"{pid}: repetitions must be {profile.repetitions}, got {repetitions}")
    if (
        profile.bootstrap_resamples is not None
        and bootstrap_resamples != profile.bootstrap_resamples
    ):
        out.append(
            f"{pid}: bootstrap_resamples must be {profile.bootstrap_resamples}, "
            f"got {bootstrap_resamples}"
        )
    if profile.temperature is not None:
        t = (params or {}).get("temperature")
        ok = isinstance(t, int | float) and not isinstance(t, bool) and math.isfinite(t)
        if not ok or not isinstance(t, int | float) or float(t) != profile.temperature:
            out.append(f"{pid}: params.temperature must be {profile.temperature}, got {t!r}")
    if profile.status == "thesis":
        # Only the thesis profile pins the scored field set in the output schema; a
        # product_default freeze stays as permissive as before profiles existed.
        for doc_type in ("contract", "boq"):
            schema = (output_schema or {}).get(doc_type)
            names = _schema_property_names(schema)
            missing = [f for f in profile.scored_fields(doc_type) if f not in names]
            if missing:
                out.append(f"{pid}: output_schema[{doc_type}] lacks scored fields {missing}")
    return out


def run_problems(profile: ProtocolProfile, run_kind: str, planned_calls: int) -> list[str]:
    want = profile.planned_calls(run_kind)
    if want is not None and planned_calls != want:
        return [f"{profile.id}: {run_kind} run must plan {want} calls, plan has {planned_calls}"]
    return []


# --- dataset structure (pure) ---------------------------------------------------------------


def gold_structure_issues(
    profile: ProtocolProfile,
    doc_type: str,
    n_gold_lines: int,
    labelled_fields: Sequence[str],
) -> list[tuple[str, str]]:
    """(code, message) for one excerpt: BoQ gold-line count and gold fields outside the
    profile's scored set (e.g. ``currency`` under thesis_v1)."""
    out: list[tuple[str, str]] = []
    if doc_type == "boq" and n_gold_lines > 0:
        lo, hi = profile.boq_gold_lines_min, profile.boq_gold_lines_max
        if n_gold_lines < lo or (hi is not None and n_gold_lines > hi):
            want = f"exactly {lo}" if hi == lo else f"{lo}..{hi if hi is not None else 'n'}"
            out.append(
                (
                    "boq_gold_lines_count",
                    f"{profile.id}: BoQ excerpt must have {want} gold line(s), has {n_gold_lines}",
                )
            )
    allowed = set(profile.scored_fields(doc_type))
    # Names outside the doc type's vocabulary are reported as unknown_gold_unit elsewhere.
    vocabulary = set(CONTRACT_FIELDS if doc_type == "contract" else BOQ_ALL_FIELDS)
    for f in sorted((set(labelled_fields) & vocabulary) - allowed):
        how = (
            "is exploratory and must not be a scored gold field"
            if f in profile.exploratory_contract_fields
            else "is not a scored field"
        )
        out.append(("field_not_in_profile", f"{profile.id}: {doc_type} gold field {f!r} {how}"))
    return out


# --- error-code display names (thesis taxonomy) ---------------------------------------------

# Stored enum values (evaluation.scoring.ErrorCategory) are never renamed; exports and thesis
# tables use these display names (A7: missing / wrong value / wrong field / unsupported value /
# invalid JSON, plus service failure).
THESIS_ERROR_LABELS: Mapping[str, str] = {
    "none": "correct",
    "missing": "missing",
    "incorrect": "wrong value",
    "wrong_field": "wrong field",
    "hallucinated": "unsupported value",
    "invalid_json": "invalid JSON",
    "infra_failure": "service failure",
}


def thesis_error_label(code: str) -> str:
    try:
        return THESIS_ERROR_LABELS[code]
    except KeyError as exc:
        raise ValueError(f"unknown error category {code!r}") from exc


# --- primary decision under an unadjusted-CI profile ----------------------------------------

EXPECTED_SIGN: Mapping[str, int] = {"S1": -1, "S2": -1, "S3": -1}


def unadjusted_ci_decision(
    contrast_id: str, estimate_pp: float | None, ci_low_pp: float | None, ci_high_pp: float | None
) -> str:
    """thesis_v1 primary decision: the UNADJUSTED 95 % percentile CI excludes 0 -> supported
    (expected negative sign) or contradicted; otherwise not_supported. Holm is not used."""
    if estimate_pp is None or ci_low_pp is None or ci_high_pp is None:
        return "not_estimable"
    if ci_low_pp <= 0.0 <= ci_high_pp:
        return "not_supported"
    sign = -1 if ci_high_pp < 0.0 else 1
    return "supported" if sign == EXPECTED_SIGN.get(contrast_id, -1) else "contradicted"
