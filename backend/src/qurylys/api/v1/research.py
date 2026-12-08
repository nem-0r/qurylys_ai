"""Research Lab API (Path A experiments). Errors are RFC 9457 problem+json."""

import base64
import binascii
import hashlib
import json
import logging
import re
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from qurylys.api.errors import ApiProblem
from qurylys.api.pagination import Cursor, Limit, paginate
from qurylys.api.schemas import Page
from qurylys.db.research_models import (
    CALL_OUTCOMES,
    CONDITIONS,
    AnalysisRun,
    ExperimentConfig,
    ExperimentRun,
    LlmCallLedger,
    ModelCall,
    ResearchDataset,
    ResearchSample,
    SampleVariant,
)
from qurylys.db.session import get_db
from qurylys.evaluation.export import COLUMNS, read_csv_rows, read_export_bytes
from qurylys.research import experiments as svc
from qurylys.research.errors import ResearchError
from qurylys.research.freeze import FreezeInputs, freeze_config
from qurylys.research.protocol import PROFILES

log = logging.getLogger(__name__)
router = APIRouter(prefix="/research", tags=["research"])
Db = Annotated[Session, Depends(get_db)]


def get_run_enqueuer() -> Callable[[uuid.UUID], None]:
    from qurylys.research.tasks import enqueue_run

    return enqueue_run


RunEnqueuer = Annotated[Callable[[uuid.UUID], None], Depends(get_run_enqueuer)]


@contextmanager
def _problems() -> Iterator[None]:
    try:
        yield
    except ResearchError as exc:
        raise ApiProblem(
            exc.status,
            exc.slug,
            exc.message,
            None,
            **({"details": exc.details} if exc.details else {}),
        ) from exc


class ExperimentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    prompt_version: str = Field(min_length=1)
    provider: str
    model_id: str
    model_version: str | None = None
    model_digest: str | None = None
    path: Literal["A", "B"] = "A"
    is_hosted: bool = False
    hosted_opt_in: bool = False
    params: dict[str, Any] = {}
    prompt_template_text: dict[str, Any]
    output_schema: dict[str, Any]
    glossary_id: uuid.UUID | None = None
    derived_from_id: uuid.UUID | None = None
    budget_cap_usd: Decimal | None = Field(default=None, ge=0)
    repetitions: int = Field(default=3, ge=1, le=10)
    bootstrap_resamples: int = Field(default=2000, ge=100)
    # Profile the draft is meant for (stored as params.protocol_profile); pilot runs of the
    # draft follow it and the freeze must agree with it.
    protocol_profile: str | None = None

    @field_validator("protocol_profile")
    @classmethod
    def _known_profile(cls, v: str | None) -> str | None:
        if v is not None and v not in PROFILES:
            raise ValueError(f"unknown protocol profile {v!r}; known: {sorted(PROFILES)}")
        return v


class ExperimentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    path: str
    status: str
    provider: str
    model_id: str
    is_hosted: bool
    hosted_opt_in: bool
    prompt_version: str
    call_order_seed: int
    model_seed: int
    bootstrap_seed: int
    repetitions: int
    budget_cap_usd: Decimal | None
    derived_from_id: uuid.UUID | None
    freeze_sha256: str | None
    freeze_manifest: dict[str, Any] | None
    frozen_at: datetime | None
    created_at: datetime


class FreezeBody(BaseModel):
    """Hashes are computed server-side from the installed code; if given they must match."""

    model_config = ConfigDict(extra="forbid")

    normalization_sha256: str | None = None
    scoring_sha256: str | None = None
    normalization_version: str | None = None
    dataset_id: uuid.UUID | None = None
    software_versions: dict[str, Any] | None = None
    frozen_by: str = "researcher"
    # Required (or stated on the draft) when dataset_id is a FINAL dataset:
    # otherwise 409 "protocol_profile_required_for_final".
    protocol_profile: str | None = None

    @field_validator("protocol_profile")
    @classmethod
    def _known_profile(cls, v: str | None) -> str | None:
        if v is not None and v not in PROFILES:
            raise ValueError(f"unknown protocol profile {v!r}; known: {sorted(PROFILES)}")
        return v


class RunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["pilot", "final"]
    dataset_id: uuid.UUID | None = None


class RunOut(BaseModel):
    id: uuid.UUID
    config_id: uuid.UUID
    dataset_id: uuid.UUID
    kind: str
    status: str
    planned_calls: int
    failure_reason: str | None


class CallOut(BaseModel):
    id: uuid.UUID
    order_position: int
    sample_ref: str
    condition: str
    repetition_index: int
    status: str
    attempts: int
    outcome: str | None
    failure_kind: str | None
    finish_reason: str | None
    error: str | None
    rendered_prompt_sha256: str
    # Sums over all ledger attempts of the call; latency of the last recorded attempt.
    latency_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Decimal | None = None
    raw_text: str | None = None


class AnalysisOut(BaseModel):
    """Latest persisted analysis of a run, exactly as exported (never recomputed here)."""

    run_id: uuid.UUID
    analysis_run_ids: list[uuid.UUID]
    is_pilot: bool
    label: str
    scoring_version: str
    analysis_plan_sha256: str
    code_commit: str | None
    created_at: datetime
    variants: list[str]
    condition_accuracy: list[dict[str, str]]
    contrasts: list[dict[str, str]]
    exports: list[str] = []


class CallsPage(BaseModel):
    items: list[CallOut]
    next_cursor: str | None


def _run_out(run: ExperimentRun) -> RunOut:
    return RunOut(
        id=run.id,
        config_id=run.config_id,
        dataset_id=run.dataset_id,
        kind=run.kind,
        status=run.status,
        planned_calls=run.planned_calls,
        failure_reason=run.failure_reason,
    )


def _config_or_404(db: Session, config_id: uuid.UUID) -> ExperimentConfig:
    config = db.get(ExperimentConfig, config_id)
    if config is None:
        raise ApiProblem(404, "not-found", "Experiment not found")
    return config


@router.post("/experiments", status_code=201, response_model=ExperimentOut)
def create_experiment(body: ExperimentCreate, response: Response, db: Db) -> ExperimentConfig:
    with _problems():
        try:
            config = svc.create_config(db, **body.model_dump())
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ApiProblem(
                409,
                "duplicate-experiment",
                "Experiment already exists",
                "(name, prompt_version, model_id) must be unique",
            ) from exc
    response.headers["Location"] = f"/api/v1/research/experiments/{config.id}"
    return config


@router.get("/experiments", response_model=Page[ExperimentOut])
def list_experiments(db: Db, limit: Limit = 50, cursor: Cursor = None) -> Page[ExperimentOut]:
    rows, nxt = paginate(
        db,
        select(ExperimentConfig),
        ExperimentConfig.created_at,
        ExperimentConfig.id,
        limit,
        cursor,
    )
    return Page[ExperimentOut](
        items=[ExperimentOut.model_validate(r) for r in rows], next_cursor=nxt
    )


@router.get("/experiments/{experiment_id}", response_model=ExperimentOut)
def get_experiment(experiment_id: uuid.UUID, db: Db) -> ExperimentConfig:
    return _config_or_404(db, experiment_id)


@router.post("/experiments/{experiment_id}/freeze", response_model=ExperimentOut)
def freeze_experiment(experiment_id: uuid.UUID, body: FreezeBody, db: Db) -> ExperimentConfig:
    with _problems():
        fields = body.model_dump(exclude_none=True)  # None -> FreezeInputs default
        config = freeze_config(db, experiment_id, FreezeInputs(**fields))
        db.commit()
    return config


def _resolve_dataset(db: Session, config: ExperimentConfig, kind: str) -> uuid.UUID:
    if kind == "final":
        bound = (config.freeze_manifest or {}).get("dataset")
        if bound:
            return uuid.UUID(bound["dataset_id"])
        raise ResearchError("config is not bound to a dataset; pass dataset_id")
    ids = list(
        db.scalars(select(ResearchDataset.id).where(ResearchDataset.kind.in_((kind, "synthetic"))))
    )
    if len(ids) != 1:
        raise ResearchError(f"{len(ids)} candidate datasets; pass dataset_id")
    return ids[0]


@router.post("/experiments/{experiment_id}/runs", status_code=201, response_model=RunOut)
def create_run(experiment_id: uuid.UUID, body: RunCreate, response: Response, db: Db) -> RunOut:
    config = _config_or_404(db, experiment_id)
    with _problems():
        dataset_id = body.dataset_id or _resolve_dataset(db, config, body.kind)
        try:
            run = svc.create_run(db, config.id, dataset_id, body.kind)
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ApiProblem(
                409, "run-refused", "Run refused", "a final run already exists for this config"
            ) from exc
    response.headers["Location"] = f"/api/v1/research/runs/{run.id}"
    return _run_out(run)


def _run_or_404(db: Session, run_id: uuid.UUID) -> ExperimentRun:
    run = db.get(ExperimentRun, run_id)
    if run is None:
        raise ApiProblem(404, "not-found", "Run not found")
    return run


@router.get("/experiments/{experiment_id}/runs", response_model=list[RunOut])
def list_runs(experiment_id: uuid.UUID, db: Db) -> list[RunOut]:
    _config_or_404(db, experiment_id)
    runs = db.scalars(
        select(ExperimentRun)
        .where(ExperimentRun.config_id == experiment_id)
        .order_by(ExperimentRun.created_at, ExperimentRun.id)
    )
    return [_run_out(r) for r in runs]


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, db: Db) -> dict[str, Any]:
    run = _run_or_404(db, run_id)
    return {
        **svc.run_progress(db, run_id),
        "config_id": str(run.config_id),
        "dataset_id": str(run.dataset_id),
    }


def _latest_analysis(
    db: Session, run_id: uuid.UUID, analysis_id: uuid.UUID | None = None
) -> tuple[ExperimentRun, AnalysisRun]:
    run = _run_or_404(db, run_id)
    if analysis_id is not None:
        latest = db.get(AnalysisRun, analysis_id)
        if latest is None or latest.experiment_run_id != run.id:
            raise ApiProblem(404, "analysis-not-found", "No analysis for this run")
    else:
        latest = db.scalars(
            select(AnalysisRun)
            .where(AnalysisRun.experiment_run_id == run.id)
            .order_by(AnalysisRun.created_at.desc(), AnalysisRun.id.desc())
        ).first()
    if latest is None:
        raise ApiProblem(404, "analysis-not-found", "No analysis for this run", "run `analyze`")
    return run, latest


def _analysis_manifest(analysis: AnalysisRun) -> dict[str, Any]:
    manifest = analysis.export_manifest
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
        raise ApiProblem(409, "analysis-export-unavailable", "Invalid analysis export manifest")
    return manifest


def _export_names(analysis: AnalysisRun) -> list[str]:
    files = _analysis_manifest(analysis)["files"]
    return [
        "analysis.json",
        "manifest.json",
        *[
            name
            for name in COLUMNS
            if isinstance(files.get(name), dict)
            and re.fullmatch(r"[a-f0-9]{64}", str(files[name].get("sha256", "")))
        ],
    ]


@router.get("/runs/{run_id}/analysis", response_model=AnalysisOut)
def get_analysis(run_id: uuid.UUID, db: Db, analysis_id: uuid.UUID | None = None) -> AnalysisOut:
    """Rows of the latest persisted analysis_run (both variants) read from its exported files,
    verified against the recorded SHA-256. 404 when no analysis exists: results are never
    computed on the fly from partial data."""
    run, latest = _latest_analysis(db, run_id, analysis_id)
    group = list(
        db.scalars(
            select(AnalysisRun)
            .where(
                AnalysisRun.experiment_run_id == run.id,
                AnalysisRun.code_commit.is_not_distinct_from(latest.code_commit),
                AnalysisRun.created_at == latest.created_at,
            )
            .order_by(AnalysisRun.variant)
        )
    )
    manifest = _analysis_manifest(latest)
    try:
        tables = {
            name: read_csv_rows(manifest, name)
            for name in ("condition_accuracy.csv", "contrasts.csv")
        }
    except (OSError, ValueError) as exc:
        raise ApiProblem(
            409, "analysis-export-unavailable", "Analysis export missing or modified"
        ) from exc
    is_pilot = bool(manifest.get("is_pilot", run.kind == "pilot"))
    return AnalysisOut(
        run_id=run.id,
        analysis_run_ids=[r.id for r in group],
        is_pilot=is_pilot,
        label="PILOT - not confirmatory" if is_pilot else "FINAL",
        scoring_version=latest.scoring_version,
        analysis_plan_sha256=latest.analysis_plan_sha256,
        code_commit=latest.code_commit,
        created_at=latest.created_at,
        variants=[r.variant for r in group],
        condition_accuracy=tables["condition_accuracy.csv"],
        contrasts=tables["contrasts.csv"],
        exports=_export_names(latest),
    )


@router.get("/runs/{run_id}/exports/{filename}")
def download_analysis_export(
    run_id: uuid.UUID, filename: str, db: Db, analysis_id: uuid.UUID | None = None
) -> Response:
    """Download persisted results only. No analysis, model calls or user paths accepted.

    JSON is a receipt from the persisted DB metadata, not an unchecked legacy disk
    manifest (old exports did not record that file's hash). Server paths are excluded.
    """
    if filename not in {*COLUMNS, "analysis.json", "manifest.json"}:
        raise ApiProblem(404, "export-not-found", "Unknown analysis export")
    run, latest = _latest_analysis(db, run_id, analysis_id)
    manifest = _analysis_manifest(latest)
    try:
        if filename == "analysis.json":
            content = get_analysis(run_id, db, latest.id).model_dump_json(indent=2).encode() + b"\n"
        elif filename == "manifest.json":
            files = manifest.get("files", {})
            content = (
                json.dumps(
                    {
                        "run_id": str(run.id),
                        "analysis_run_id": str(latest.id),
                        "analysis_kind": "pilot"
                        if manifest.get("is_pilot", run.kind == "pilot")
                        else "final",
                        "scoring_version": latest.scoring_version,
                        "analysis_plan_sha256": latest.analysis_plan_sha256,
                        "code_commit": latest.code_commit,
                        "files": {
                            name: {"sha256": files[name]["sha256"], "rows": files[name].get("rows")}
                            for name in _export_names(latest)
                            if name in COLUMNS
                        },
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                    indent=2,
                )
                + "\n"
            ).encode()
        else:
            content = read_export_bytes(manifest, filename)
    except (OSError, ValueError) as exc:
        raise ApiProblem(
            409, "analysis-export-unavailable", "Analysis export missing or modified"
        ) from exc
    return Response(
        content,
        media_type="application/json" if filename.endswith(".json") else "text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="qurylys-{run.id}-{filename}"',
            "ETag": f'"{hashlib.sha256(content).hexdigest()}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/runs/{run_id}/start", status_code=202, response_model=RunOut)
def start_run(run_id: uuid.UUID, db: Db, enqueue: RunEnqueuer) -> RunOut:
    run = _run_or_404(db, run_id)
    if run.status not in ("planned", "incomplete", "paused"):
        raise ApiProblem(409, "invalid-run-transition", f"cannot start a {run.status} run")
    enqueue(run.id)
    return _run_out(run)


@router.post("/runs/{run_id}/pause", response_model=RunOut)
def pause_run(run_id: uuid.UUID, db: Db) -> RunOut:
    _run_or_404(db, run_id)
    with _problems():
        run = svc.pause_run(db, run_id)
        db.commit()
    return _run_out(run)


@router.post("/runs/{run_id}/resume", status_code=202, response_model=RunOut)
def resume_run(run_id: uuid.UUID, db: Db, enqueue: RunEnqueuer, force: bool = False) -> RunOut:
    """Resume re-queues only claims whose lease expired; `force=true` is the operator override
    that treats every started call as orphaned (use only when no worker is alive)."""
    _run_or_404(db, run_id)
    with _problems():
        run = svc.resume_run(db, run_id, force=force)
        db.commit()
    try:
        enqueue(run.id)
    except Exception:  # state is durable; the beat-scheduled reconciler republishes
        log.exception("research resume: enqueue failed for %s; reconciler will retry", run.id)
    return _run_out(run)


@router.post("/runs/{run_id}/cancel", response_model=RunOut)
def cancel_run(run_id: uuid.UUID, db: Db) -> RunOut:
    _run_or_404(db, run_id)
    with _problems():
        run = svc.cancel_run(db, run_id)
        db.commit()
    return _run_out(run)


def _decode_pos(cursor: str) -> int:
    try:
        return int(base64.urlsafe_b64decode(cursor.encode()).decode())
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise ApiProblem(400, "invalid-cursor", "Invalid cursor", "Malformed cursor") from exc


@router.get("/runs/{run_id}/calls", response_model=CallsPage)
def list_calls(
    run_id: uuid.UUID,
    db: Db,
    limit: Limit = 50,
    cursor: Cursor = None,
    status: Annotated[Literal["pending", "started", "terminal"] | None, Query()] = None,
    condition: Annotated[str | None, Query()] = None,
    outcome: Annotated[str | None, Query()] = None,
    include_raw: bool = False,
) -> CallsPage:
    """Keyset pagination by execution order (order_position ascending)."""
    _run_or_404(db, run_id)
    if condition is not None and condition not in CONDITIONS:
        raise ApiProblem(422, "validation-error", "Invalid condition", f"one of {CONDITIONS}")
    if outcome is not None and outcome not in CALL_OUTCOMES:
        raise ApiProblem(422, "validation-error", "Invalid outcome", f"one of {CALL_OUTCOMES}")
    stmt = (
        select(ModelCall, ResearchSample.source_doc_ref, SampleVariant.condition)
        .join(SampleVariant, SampleVariant.id == ModelCall.sample_variant_id)
        .join(ResearchSample, ResearchSample.id == SampleVariant.sample_id)
        .where(ModelCall.experiment_run_id == run_id)
        .order_by(ModelCall.order_position)
        .limit(limit + 1)
    )
    if status:
        stmt = stmt.where(ModelCall.status == status)
    if condition:
        stmt = stmt.where(SampleVariant.condition == condition)
    if outcome:
        stmt = stmt.where(ModelCall.outcome == outcome)
    if cursor:
        stmt = stmt.where(ModelCall.order_position > _decode_pos(cursor))
    rows = list(db.execute(stmt).all())
    nxt = None
    if len(rows) > limit:
        rows = rows[:limit]
        nxt = base64.urlsafe_b64encode(str(rows[-1][0].order_position).encode()).decode()
    usage = _usage(db, [r[0].id for r in rows])
    items = [
        CallOut(
            id=c.id,
            order_position=c.order_position,
            sample_ref=ref,
            condition=cond,
            repetition_index=c.repetition_index,
            status=c.status,
            attempts=c.attempts,
            outcome=c.outcome,
            failure_kind=c.failure_kind,
            finish_reason=c.finish_reason,
            error=c.error,
            rendered_prompt_sha256=c.rendered_prompt_sha256,
            **usage.get(c.id, {}),
            raw_text=c.raw_text if include_raw else None,
        )
        for c, ref, cond in rows
    ]
    return CallsPage(items=items, next_cursor=nxt)


def _usage(db: Session, call_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    """Ledger totals per call (all attempts), as in calls.csv."""
    if not call_ids:
        return {}
    out: dict[uuid.UUID, dict[str, Any]] = {}
    sums = db.execute(
        select(
            LlmCallLedger.model_call_id,
            func.sum(LlmCallLedger.input_tokens),
            func.sum(LlmCallLedger.output_tokens),
            func.sum(LlmCallLedger.cost_usd),
        )
        .where(LlmCallLedger.model_call_id.in_(call_ids))
        .group_by(LlmCallLedger.model_call_id)
    ).all()
    for cid, tin, tout, cost in sums:
        if cid is None:
            continue
        out[cid] = {"input_tokens": tin, "output_tokens": tout, "cost_usd": cost}
    last = db.execute(
        select(LlmCallLedger.model_call_id, LlmCallLedger.latency_ms)
        .where(LlmCallLedger.model_call_id.in_(call_ids), LlmCallLedger.latency_ms.is_not(None))
        .order_by(LlmCallLedger.model_call_id, LlmCallLedger.attempt_no, LlmCallLedger.created_at)
    ).all()
    for cid, latency in last:
        if cid is not None:
            out.setdefault(cid, {})["latency_ms"] = latency
    return out
