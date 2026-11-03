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

from qurylys.db.research_models import ExperimentConfig, ResearchDataset
from qurylys.research.dataset import (
    dataset_content_hash,
    glossary_sha256,
    gold_set_sha256,
    load_variant_refs,
    validate_dataset,
)
from qurylys.research.errors import FreezeError, FrozenConfigError, NotFoundError
from qurylys.research.hashing import sha256_bytes, sha256_json
from qurylys.research.plan import build_call_plan, plan_sha256, validate_template

# backend/src/qurylys/research/freeze.py -> repo root is parents[4]
DEFAULT_ANALYSIS_PLAN = Path(__file__).resolve().parents[4] / "docs" / "ANALYSIS_PLAN.md"


@dataclass(frozen=True)
class FreezeInputs:
    normalization_sha256: str
    scoring_sha256: str
    normalization_version: str | None = None
    dataset_id: Any = None  # dataset the final run is bound to (needed for final runs)
    analysis_plan_path: Path = DEFAULT_ANALYSIS_PLAN
    software_versions: dict[str, Any] | None = None
    frozen_by: str = "researcher"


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
) -> dict[str, Any]:
    """Pure function of its inputs; the freeze hash is sha256_json(manifest)."""
    template = config.prompt_template_text
    return {
        "path": config.path,
        "schema_sha256": sha256_json(config.output_schema),
        "glossary_sha256": glossary_hash,
        "normalization": {"sha256": normalization_sha256, "version": normalization_version},
        "scoring_sha256": scoring_sha256,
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


def freeze_config(session: Session, config_id: Any, inputs: FreezeInputs) -> ExperimentConfig:
    """Compute and store the freeze manifest; refuse if any checklist item fails. Caller commits."""
    config = session.scalar(
        select(ExperimentConfig).where(ExperimentConfig.id == config_id).with_for_update()
    )
    if config is None:
        raise NotFoundError("experiment config not found")
    if config.frozen_at is not None:
        raise FrozenConfigError("config is already frozen")

    problems = validate_template(config.prompt_template_text)
    if not config.output_schema:
        problems.append("output_schema is missing")
    if not config.model_id.strip():
        problems.append("model_id is missing")
    if config.is_hosted and not config.hosted_opt_in:
        problems.append("hosted model requires hosted_opt_in")
    for name, value in (
        ("normalization_sha256", inputs.normalization_sha256),
        ("scoring_sha256", inputs.scoring_sha256),
    ):
        if len(value) != 64:
            problems.append(f"{name} must be a 64-char sha256 hex digest")

    dataset_block: dict[str, Any] | None = None
    if inputs.dataset_id is not None:
        dataset = session.get(ResearchDataset, inputs.dataset_id)
        if dataset is None:
            raise NotFoundError("dataset not found")
        if dataset.kind == "pilot":
            problems.append("a config is bound to the final dataset, not to a pilot dataset")
        if dataset.frozen_at is None:
            problems.append("dataset is not frozen")
        else:
            report = validate_dataset(session, dataset.id)
            problems.extend(f"dataset: {i.code}: {i.message}" for i in report.issues)
        if config.is_hosted and not dataset.hosted_use_permitted:
            problems.append("dataset.hosted_use_permitted is false")
        if not problems:
            dataset_block = _dataset_block(session, config, dataset.id)
    if problems:
        raise FreezeError("freeze refused", details=problems)

    plan_hash = _plan_hash_from_file(inputs.analysis_plan_path)
    glossary_hash = (
        glossary_sha256(session, config.glossary_id) if config.glossary_id is not None else None
    )
    manifest = build_manifest(
        config,
        normalization_sha256=inputs.normalization_sha256,
        normalization_version=inputs.normalization_version,
        scoring_sha256=inputs.scoring_sha256,
        glossary_hash=glossary_hash,
        analysis_plan_sha256=plan_hash,
        dataset=dataset_block,
        software_versions=inputs.software_versions,
    )
    session.execute(
        update(ExperimentConfig)
        .where(ExperimentConfig.id == config.id)
        .values(
            status="frozen",
            frozen_at=func.now(),
            frozen_by=inputs.frozen_by,
            normalization_sha256=inputs.normalization_sha256,
            scoring_sha256=inputs.scoring_sha256,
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
    """Recompute the manifest from current artifacts; return mismatching keys (empty = intact)."""
    stored = config.freeze_manifest
    if config.status != "frozen" or stored is None or config.freeze_sha256 is None:
        return ["config is not frozen"]
    bound = stored.get("dataset")
    block = _dataset_block(session, config, bound["dataset_id"]) if bound else None
    current = build_manifest(
        config,
        normalization_sha256=config.normalization_sha256,
        normalization_version=(stored.get("normalization") or {}).get("version"),
        scoring_sha256=config.scoring_sha256,
        glossary_hash=(
            glossary_sha256(session, config.glossary_id) if config.glossary_id is not None else None
        ),
        analysis_plan_sha256=sha256_bytes(analysis_plan_path.read_bytes())
        if analysis_plan_path.is_file()
        else "missing",
        dataset=block,
        software_versions=config.software_versions,
    )
    diffs = [k for k in sorted(set(stored) | set(current)) if stored.get(k) != current.get(k)]
    if not diffs and sha256_json(current) != config.freeze_sha256:
        diffs.append("freeze_sha256")
    return diffs
