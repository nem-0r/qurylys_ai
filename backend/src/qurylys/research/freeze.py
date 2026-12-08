"""Freeze an experiment_config (BP-09 step 4, RESEARCH_DESIGN 15).

The freeze computes SHA-256 over a canonical JSON manifest (hashes only, no document text) and
stores it. After that the row is immutable: a DB trigger (migration 0003) rejects UPDATE/DELETE
except the frozen -> superseded status change; this module adds the pre-conditions and
`verify_frozen`, which the runner calls before a final run.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from qurylys.db.research_models import ExperimentConfig, ExperimentRun, ResearchDataset
from qurylys.evaluation import codehash
from qurylys.evaluation.normalize import NORMALIZATION_VERSION, normalization_sha256
from qurylys.evaluation.schema import unsupported_keywords
from qurylys.evaluation.scoring import SCORING_VERSION, scoring_sha256
from qurylys.research.dataset import (
    dataset_content_hash,
    glossary_full_sha256,
    glossary_sha256,
    load_variant_refs,
    validate_dataset,
)
from qurylys.research.errors import FreezeError, FrozenConfigError, NotFoundError
from qurylys.research.gold import gold_set_sha256
from qurylys.research.hashing import git_commit, sha256_bytes, sha256_json
from qurylys.research.invocation import model_identity_problems, params_problems
from qurylys.research.plan import build_call_plan, plan_sha256, validate_template
from qurylys.research.protocol import (
    PROFILE_REQUIRED_FOR_FINAL,
    PROFILES,
    ProfileRequiredError,
    ProtocolProfile,
    UnknownProfileError,
    draft_profile_id,
    profile_from_manifest,
    resolve_freeze_profile,
)
from qurylys.research.protocol import config_problems as profile_config_problems
from qurylys.research.protocol import run_problems as profile_run_problems

# backend/src/qurylys/research/freeze.py -> repo root is parents[4]
DEFAULT_ANALYSIS_PLAN = Path(__file__).resolve().parents[4] / "docs" / "ANALYSIS_PLAN.md"


@dataclass(frozen=True)
class FreezeInputs:
    """Freeze request. The normalisation/scoring hashes are computed from the code that is
    actually installed; if a caller supplies them they must match (stale inputs are refused)."""

    normalization_sha256: str | None = None
    scoring_sha256: str | None = None
    normalization_version: str | None = None
    dataset_id: Any = None  # dataset the final run is bound to (needed for final runs)
    analysis_plan_path: Path = DEFAULT_ANALYSIS_PLAN
    software_versions: dict[str, Any] | None = None
    frozen_by: str = "researcher"
    # Research protocol profile (research.protocol): "thesis_v1" | "product_default".
    # None = not stated: the draft's params.protocol_profile, else product_default; a config
    # bound to a FINAL dataset must state it (protocol_profile_required_for_final).
    protocol_profile: str | None = None


def code_block(commit: str | None = None) -> dict[str, Any]:
    """Executable evaluation code (RD 15.2 "normaliser code", "scoring code (file hashes + git
    commit)"): per-file SHA-256 of normalisation, scoring, matching, grounding, aggregation,
    bootstrap, export and the research prompt/schema/gold/scoring/analysis modules."""
    files = codehash.evaluation_code_files()
    return {
        "files": files,
        "sha256": sha256_json(files),
        "git_commit": commit if commit is not None else git_commit(),
    }


def build_manifest(
    config: ExperimentConfig,
    *,
    normalization_sha256: str | None,
    normalization_version: str | None,
    scoring_sha256: str | None,
    glossary_hash: str | None,
    analysis_plan_sha256: str,
    dataset: dict[str, Any] | None,
    software_versions: dict[str, Any] | None,
    code: dict[str, Any] | None = None,
    scoring_version: str | None = None,
    protocol: dict[str, Any] | None = None,
    glossary_full_hash: str | None = None,
) -> dict[str, Any]:
    """Pure function of its inputs; the freeze hash is sha256_json(manifest).

    ``protocol`` (the profile's manifest block) and ``glossary_full_hash`` are added only for
    configs frozen with a protocol profile, so manifests frozen before profiles existed are
    reproduced byte-for-byte by ``verify_frozen``."""
    template = config.prompt_template_text
    extra: dict[str, Any] = {}
    if protocol is not None:
        extra = {
            "protocol": protocol,
            "glossary_id": str(config.glossary_id) if config.glossary_id is not None else None,
            "glossary_full_sha256": glossary_full_hash,
        }
    return {
        **extra,
        "path": config.path,
        "schema_sha256": sha256_json(config.output_schema),
        "glossary_sha256": glossary_hash,
        "normalization": {"sha256": normalization_sha256, "version": normalization_version},
        "scoring_sha256": scoring_sha256,
        "scoring_version": scoring_version,
        "code": code,
        "prompt_sha256": sha256_json(template),
        "prompt_sha256_by_doc_type": {k: sha256_json(v) for k, v in sorted(template.items())},
        "analysis_plan_sha256": analysis_plan_sha256,
        "model": {
            "provider": config.provider,
            "model_id": config.model_id,
            "model_version": config.model_version,
            "model_digest": config.model_digest,
            "is_hosted": config.is_hosted,
            "hosted_opt_in": config.hosted_opt_in,
        },
        "params": config.params,
        "seeds": {
            "order": config.call_order_seed,
            "model": config.model_seed,
            "bootstrap": config.bootstrap_seed,
        },
        "repetitions": config.repetitions,
        "bootstrap_resamples": config.bootstrap_resamples,
        "budget_cap_usd": str(config.budget_cap_usd) if config.budget_cap_usd is not None else None,
        "dataset": dataset,
        "software_versions": software_versions,
    }


def _dataset_block(session: Session, config: ExperimentConfig, dataset_id: Any) -> dict[str, Any]:
    plan = build_call_plan(
        load_variant_refs(session, dataset_id), config.repetitions, config.call_order_seed
    )
    return {
        "dataset_id": str(dataset_id),
        "content_hash": dataset_content_hash(session, dataset_id),
        "gold_sha256": gold_set_sha256(session, dataset_id),
        "call_plan_sha256": plan_sha256(plan),
        "planned_calls": len(plan),
    }


def _plan_hash_from_file(path: Path) -> str:
    try:
        return sha256_bytes(path.read_bytes())
    except OSError as exc:
        raise FreezeError(f"analysis plan not readable: {path}") from exc


def config_problems(config: ExperimentConfig, profile: ProtocolProfile | None = None) -> list[str]:
    """Checklist items that depend only on the config row (RD 12, 15.1-15.2), plus the
    protocol profile's config rules (repetitions, temperature, B, scored fields in schema)."""
    problems = validate_template(config.prompt_template_text)
    if profile is not None:
        problems += profile_config_problems(
            profile,
            path=config.path,
            repetitions=config.repetitions,
            bootstrap_resamples=config.bootstrap_resamples,
            params=config.params,
            output_schema=config.output_schema,
        )
    if not config.output_schema:
        problems.append("output_schema is missing")
    else:
        for doc_type in sorted(config.prompt_template_text or {}):
            schema = config.output_schema.get(doc_type)
            if not isinstance(schema, dict) or not schema:
                problems.append(f"output_schema has no schema for {doc_type}")
                continue
            bad = unsupported_keywords(schema)
            if bad:
                problems.append(f"output_schema[{doc_type}] uses unenforced keywords {bad}")
    if not config.model_id.strip():
        problems.append("model_id is missing")
    problems += model_identity_problems(
        config.provider, config.model_id, config.model_version, config.model_digest
    )
    problems += params_problems(config.params, frozen=True)
    if config.is_hosted and not config.hosted_opt_in:
        problems.append("hosted model requires hosted_opt_in")
    return problems


def freeze_config(session: Session, config_id: Any, inputs: FreezeInputs) -> ExperimentConfig:
    """Compute and store the freeze manifest; refuse if any checklist item fails. Caller commits."""
    config = session.scalar(
        select(ExperimentConfig).where(ExperimentConfig.id == config_id).with_for_update()
    )
    if config is None:
        raise NotFoundError("experiment config not found")
    if config.frozen_at is not None:
        raise FrozenConfigError("config is already frozen")

    bound_kind: str | None = None
    if inputs.dataset_id is not None:
        bound_kind = session.scalar(
            select(ResearchDataset.kind).where(ResearchDataset.id == inputs.dataset_id)
        )
    try:
        profile = resolve_freeze_profile(
            inputs.protocol_profile, draft_profile_id(config), bound_kind
        )
    except ProfileRequiredError as exc:
        raise FreezeError(
            PROFILE_REQUIRED_FOR_FINAL,
            details=[
                "a config bound to a final dataset must be frozen with an explicit protocol "
                f"profile ({' | '.join(sorted(PROFILES))}); none was given at freeze or on "
                "the draft config"
            ],
        ) from exc
    except UnknownProfileError as exc:
        raise FreezeError(str(exc)) from exc
    problems = config_problems(config, profile)
    norm_sha, score_sha = normalization_sha256(), scoring_sha256()
    for name, supplied, actual in (
        ("normalization_sha256", inputs.normalization_sha256, norm_sha),
        ("scoring_sha256", inputs.scoring_sha256, score_sha),
    ):
        if supplied is not None and supplied != actual:
            problems.append(
                f"{name} must be a 64-char sha256 hex digest of the installed code "
                f"(supplied {supplied[:12]!r}, installed {actual[:12]})"
            )
    if inputs.normalization_version not in (None, NORMALIZATION_VERSION):
        problems.append(
            f"normalization_version {inputs.normalization_version!r} != installed "
            f"{NORMALIZATION_VERSION}"
        )

    dataset_block: dict[str, Any] | None = None
    glossary_id = config.glossary_id
    if inputs.dataset_id is not None:
        dataset = session.get(ResearchDataset, inputs.dataset_id)
        if dataset is None:
            raise NotFoundError("dataset not found")
        if dataset.kind == "pilot":
            problems.append("a config is bound to the final dataset, not to a pilot dataset")
        if dataset.frozen_at is None:
            problems.append("dataset is not frozen")
        else:
            report = validate_dataset(session, dataset.id, profile=profile)
            problems.extend(f"dataset: {i.code}: {i.message}" for i in report.issues)
        if config.is_hosted and not dataset.hosted_use_permitted:
            problems.append("dataset.hosted_use_permitted is false")
        # Gap #4: the dataset's glossary becomes part of the frozen config content.
        if dataset.glossary_id is not None:
            if glossary_id is None:
                glossary_id = dataset.glossary_id
                referenced = session.scalar(
                    select(func.count())
                    .select_from(ExperimentRun)
                    .where(ExperimentRun.config_id == config.id)
                )
                if referenced:  # inputs of a referenced draft are immutable (DB trigger)
                    problems.append(
                        "config has no glossary_id but the bound dataset has one, and a run "
                        "already references the config: derive a new config with glossary_id"
                    )
            elif glossary_id != dataset.glossary_id:
                problems.append("config.glossary_id differs from the bound dataset's glossary")
        if not problems:
            dataset_block = _dataset_block(session, config, dataset.id)
            problems += profile_run_problems(profile, "final", dataset_block["planned_calls"])
    if problems:
        raise FreezeError("freeze refused", details=problems)

    plan_hash = _plan_hash_from_file(inputs.analysis_plan_path)
    if glossary_id != config.glossary_id:
        session.execute(
            update(ExperimentConfig)
            .where(ExperimentConfig.id == config.id)
            .values(glossary_id=glossary_id)
        )
        session.flush()
        session.refresh(config)
    glossary_hash = (
        glossary_sha256(session, config.glossary_id) if config.glossary_id is not None else None
    )
    glossary_full = (
        glossary_full_sha256(session, config.glossary_id)
        if config.glossary_id is not None
        else None
    )
    manifest = build_manifest(
        config,
        normalization_sha256=norm_sha,
        normalization_version=NORMALIZATION_VERSION,
        scoring_sha256=score_sha,
        scoring_version=SCORING_VERSION,
        code=code_block(),
        glossary_hash=glossary_hash,
        analysis_plan_sha256=plan_hash,
        dataset=dataset_block,
        software_versions=inputs.software_versions,
        protocol=profile.manifest_block(),
        glossary_full_hash=glossary_full,
    )
    session.execute(
        update(ExperimentConfig)
        .where(ExperimentConfig.id == config.id)
        .values(
            status="frozen",
            frozen_at=func.now(),
            frozen_by=inputs.frozen_by,
            normalization_sha256=norm_sha,
            scoring_sha256=score_sha,
            analysis_plan_sha256=plan_hash,
            schema_sha256=manifest["schema_sha256"],
            prompt_sha256=manifest["prompt_sha256"],
            software_versions=inputs.software_versions,
            freeze_manifest=manifest,
            freeze_sha256=sha256_json(manifest),
        )
    )
    session.flush()
    session.refresh(config)
    return config


def verify_frozen(
    session: Session, config: ExperimentConfig, *, analysis_plan_path: Path = DEFAULT_ANALYSIS_PLAN
) -> list[str]:
    """Recompute the manifest from the CURRENT artifacts and code; return mismatching keys.

    Nothing is taken from the stored hashes except the informational git commit: the
    normaliser/scoring hashes and every code-file hash are recomputed from the installed
    source, so changed scoring logic is detected even if no version string was bumped.
    """
    stored = config.freeze_manifest
    if config.status != "frozen" or stored is None or config.freeze_sha256 is None:
        return ["config is not frozen"]
    bound = stored.get("dataset")
    block = _dataset_block(session, config, bound["dataset_id"]) if bound else None
    stored_code = stored.get("code") or {}
    protocol_block: dict[str, Any] | None = None
    if "protocol" in stored:
        try:
            protocol_block = profile_from_manifest(stored).manifest_block()
        except UnknownProfileError:
            protocol_block = {"error": "profile changed or unknown"}
    current = build_manifest(
        config,
        normalization_sha256=normalization_sha256(),
        normalization_version=NORMALIZATION_VERSION,
        scoring_sha256=scoring_sha256(),
        scoring_version=SCORING_VERSION,
        code=code_block(stored_code.get("git_commit")),
        glossary_hash=(
            glossary_sha256(session, config.glossary_id) if config.glossary_id is not None else None
        ),
        analysis_plan_sha256=sha256_bytes(analysis_plan_path.read_bytes())
        if analysis_plan_path.is_file()
        else "missing",
        dataset=block,
        software_versions=config.software_versions,
        protocol=protocol_block,
        glossary_full_hash=(
            glossary_full_sha256(session, config.glossary_id)
            if config.glossary_id is not None
            else None
        ),
    )
    diffs = [k for k in sorted(set(stored) | set(current)) if stored.get(k) != current.get(k)]
    if "code" in diffs:
        cur_files = current["code"]["files"]
        old_files = stored_code.get("files") or {}
        changed = sorted(
            f for f in set(cur_files) | set(old_files) if cur_files.get(f) != old_files.get(f)
        )
        diffs += [f"code:{f}" for f in changed]
    if not diffs and sha256_json(current) != config.freeze_sha256:
        diffs.append("freeze_sha256")
    if config.normalization_sha256 != current["normalization"]["sha256"]:
        diffs.append("normalization_sha256 (column)")
    if config.scoring_sha256 != current["scoring_sha256"]:
        diffs.append("scoring_sha256 (column)")
    return diffs
