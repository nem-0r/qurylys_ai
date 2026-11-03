"""Research Lab API (Path A experiments). Errors are RFC 9457 problem+json."""

import base64
import binascii
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from qurylys.api.errors import ApiProblem
from qurylys.api.pagination import Cursor, Limit, paginate
from qurylys.api.schemas import Page
from qurylys.db.research_models import (
    ExperimentConfig,
    ExperimentRun,
    ModelCall,
    ResearchDataset,
    ResearchSample,
    SampleVariant,
)
from qurylys.db.session import get_db
from qurylys.research import experiments as svc
from qurylys.research.errors import ResearchError
from qurylys.research.freeze import FreezeInputs, freeze_config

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
    model_config = ConfigDict(extra="forbid")

    normalization_sha256: str
    scoring_sha256: str
    normalization_version: str | None = None
    dataset_id: uuid.UUID | None = None
    software_versions: dict[str, Any] | None = None
    frozen_by: str = "researcher"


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
    raw_text: str | None = None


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
        config = freeze_config(db, experiment_id, FreezeInputs(**body.model_dump()))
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


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, db: Db) -> dict[str, Any]:
    _run_or_404(db, run_id)
    return svc.run_progress(db, run_id)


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
def resume_run(run_id: uuid.UUID, db: Db, enqueue: RunEnqueuer) -> RunOut:
    _run_or_404(db, run_id)
    with _problems():
        run = svc.resume_run(db, run_id)
        db.commit()
    enqueue(run.id)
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
    include_raw: bool = False,
) -> CallsPage:
    """Keyset pagination by execution order (order_position ascending)."""
    _run_or_404(db, run_id)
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
    if cursor:
        stmt = stmt.where(ModelCall.order_position > _decode_pos(cursor))
    rows = list(db.execute(stmt).all())
    nxt = None
    if len(rows) > limit:
        rows = rows[:limit]
        nxt = base64.urlsafe_b64encode(str(rows[-1][0].order_position).encode()).decode()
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
            raw_text=c.raw_text if include_raw else None,
        )
        for c, ref, cond in rows
    ]
    return CallsPage(items=items, next_cursor=nxt)
