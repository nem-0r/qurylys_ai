"""Idempotent, resumable research runner (BP-09).

Guarantees
- Every planned call is a pre-inserted `model_call` row (unique per run/variant/repetition).
- A call is claimed by a conditional UPDATE pending -> started and finished by a conditional
  UPDATE started -> terminal. Re-delivery, resume and concurrent workers can therefore neither
  duplicate nor lose a repetition: only one terminal write can ever win, and terminal rows are
  immutable (DB trigger).
- Model failures (invalid JSON, schema error) are results and are NEVER retried.
  Infra failures are retried up to `max_infra_attempts`, then recorded as `infra_failure`.
- Every provider attempt is written to the ledger through the injected LedgerWriter.
- A budget refusal stops the run as `incomplete`; the refused call returns to `pending`.
"""

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.research_models import (
    ExperimentConfig,
    ExperimentRun,
    ModelCall,
    ResearchDataset,
    ResearchSample,
    SampleVariant,
)
from qurylys.inference.base import (
    BudgetExceededError,
    CallPurpose,
    FailureKind,
    LedgerEntry,
    LedgerWriter,
    LlmCallError,
    LlmProvider,
    LlmResponse,
    StructuredRequest,
)
from qurylys.research.experiments import recover_orphans
from qurylys.research.freeze import verify_frozen
from qurylys.research.plan import build_call_plan as build_call_plan  # re-export

log = logging.getLogger(__name__)

OutputValidator = Callable[[str, dict[str, Any]], str | None]
"""(doc_type, parsed_json) -> error message if the output violates the schema, else None."""


@dataclass
class RunnerSettings:
    max_infra_attempts: int = 3
    backoff_base_s: float = 1.0
    sleep: Callable[[float], None] = time.sleep
    orphan_timeout_s: float = 1900.0  # > celery task_time_limit; explicit resume ignores it
    chunk_size: int = 50


class CallResult(StrEnum):
    EXECUTED = "executed"
    SKIPPED = "skipped"  # not pending: already claimed or terminal
    BUDGET_STOP = "budget_stop"


@dataclass
class RunSummary:
    executed: int = 0
    skipped: int = 0
    remaining: int = 0
    status: str = ""
    stopped_by: str | None = None  # paused | cancelled | budget | max_calls | None


@dataclass
class _Claim:
    call_id: Any
    run_id: Any
    request: StructuredRequest
    doc_type: str
    seed: int | None


def _claim(
    session_factory: sessionmaker[Session], call_id: Any, config: ExperimentConfig
) -> _Claim | None:
    with session_factory.begin() as s:
        got = s.execute(
            update(ModelCall)
            .where(ModelCall.id == call_id, ModelCall.status == "pending")
            .values(status="started", started_at=func.now())
            .returning(
                ModelCall.experiment_run_id,
                ModelCall.rendered_prompt_text,
                ModelCall.model_seed_used,
                ModelCall.sample_variant_id,
            )
        ).first()
        if got is None:
            return None
        run_id, rendered, seed, variant_id = got
        doc_type = s.scalar(
            select(ResearchSample.doc_type)
            .join(SampleVariant, SampleVariant.sample_id == ResearchSample.id)
            .where(SampleVariant.id == variant_id)
        )
    assert doc_type is not None
    payload = json.loads(rendered)
    schema = (config.output_schema or {}).get(doc_type, {})
    request = StructuredRequest(
        system=payload["system"], user=payload["user"], json_schema=schema, schema_name=doc_type
    )
    return _Claim(call_id, run_id, request, doc_type, seed)


def _bump_attempt(session_factory: sessionmaker[Session], call_id: Any) -> int | None:
    with session_factory.begin() as s:
        return s.scalar(
            update(ModelCall)
            .where(ModelCall.id == call_id, ModelCall.status == "started")
            .values(attempts=ModelCall.attempts + 1)
            .returning(ModelCall.attempts)
        )


def _finish(
    session_factory: sessionmaker[Session],
    call_id: Any,
    *,
    outcome: str,
    failure_kind: str,
    resp: LlmResponse | None = None,
    error: str | None = None,
) -> bool:
    with session_factory.begin() as s:
        result = s.execute(
            update(ModelCall)
            .where(ModelCall.id == call_id, ModelCall.status == "started")
            .values(
                status="terminal",
                outcome=outcome,
                failure_kind=failure_kind,
                finish_reason=resp.finish_reason if resp else None,
                raw_text=resp.raw_text if resp else None,
                parsed_output=resp.parsed if resp else None,
                error=error,
                finished_at=func.now(),
            )
        )
    return bool(result.rowcount)  # type: ignore[attr-defined]


def _release(session_factory: sessionmaker[Session], call_id: Any) -> None:
    """Budget refusal: no provider call was made, so the attempt does not count."""
    with session_factory.begin() as s:
        s.execute(
            update(ModelCall)
            .where(ModelCall.id == call_id, ModelCall.status == "started")
            .values(status="pending", attempts=func.greatest(ModelCall.attempts - 1, 0))
        )


def execute_call(
    session_factory: sessionmaker[Session],
    call_id: Any,
    config: ExperimentConfig,
    *,
    provider: LlmProvider,
    ledger: LedgerWriter,
    settings: RunnerSettings,
    provider_for_seed: Callable[[int], LlmProvider] | None = None,
    output_validator: OutputValidator | None = None,
) -> CallResult:
    claim = _claim(session_factory, call_id, config)
    if claim is None:
        return CallResult.SKIPPED
    active = (
        provider_for_seed(claim.seed) if provider_for_seed and claim.seed is not None else provider
    )

    def entry(attempt_no: int, outcome: str, **kw: Any) -> LedgerEntry:
        return LedgerEntry(
            purpose=CallPurpose.RESEARCH,
            config=active.config,
            is_hosted=active.is_hosted,
            experiment_run_id=str(claim.run_id),
            model_call_id=str(claim.call_id),
            attempt_no=attempt_no,
            outcome=outcome,
            **kw,
        )

    last_error = "no attempt made"
    for i in range(1, settings.max_infra_attempts + 1):
        attempt_no = _bump_attempt(session_factory, claim.call_id)
        if attempt_no is None:  # claim lost (orphan recovery by another operator): stand down
            return CallResult.SKIPPED
        try:
            resp = active.complete_structured(claim.request)
        except BudgetExceededError as exc:
            ledger.record(
                entry(attempt_no, "budget_refused", failure_kind=FailureKind.INFRA, error=str(exc))
            )
            _release(session_factory, claim.call_id)
            return CallResult.BUDGET_STOP
        except LlmCallError as exc:
            ledger.record(
                entry(
                    attempt_no,
                    "model_failure" if exc.kind is FailureKind.MODEL else "infra_failure",
                    failure_kind=exc.kind,
                    error=str(exc),
                )
            )
            if exc.kind is FailureKind.MODEL:
                _finish(
                    session_factory,
                    claim.call_id,
                    outcome="schema_error",
                    failure_kind="model",
                    error=str(exc),
                )
                return CallResult.EXECUTED
            last_error = str(exc)
        except Exception as exc:  # adapter bug / unknown error: treat as infra, keep the text
            last_error = f"{type(exc).__name__}: {exc}"
            ledger.record(
                entry(attempt_no, "infra_failure", failure_kind=FailureKind.INFRA, error=last_error)
            )
        else:
            outcome, kind, err = "ok", "none", None
            if resp.parsed is None:
                outcome, kind, err = "invalid_json", "model", resp.parse_error
            elif output_validator is not None:
                err = output_validator(claim.doc_type, resp.parsed)
                if err:
                    outcome, kind = "schema_error", "model"
            ledger.record(
                entry(
                    attempt_no,
                    "ok" if outcome == "ok" else "model_failure",
                    failure_kind=FailureKind.MODEL if kind == "model" else None,
                    error=err,
                    input_tokens=resp.input_tokens,
                    output_tokens=resp.output_tokens,
                    cost_usd=resp.cost_usd,
                    latency_ms=resp.latency_ms,
                )
            )
            _finish(
                session_factory,
                claim.call_id,
                outcome=outcome,
                failure_kind=kind,
                resp=resp,
                error=err,
            )
            return CallResult.EXECUTED
        if i < settings.max_infra_attempts:
            settings.sleep(settings.backoff_base_s * 2 ** (i - 1))
    _finish(
        session_factory,
        claim.call_id,
        outcome="infra_failure",
        failure_kind="infra",
        error=last_error,
    )
    return CallResult.EXECUTED


def _fail(session_factory: sessionmaker[Session], run_id: Any, reason: str) -> None:
    with session_factory.begin() as s:
        s.execute(
            update(ExperimentRun)
            .where(
                ExperimentRun.id == run_id, ExperimentRun.status.notin_(("completed", "cancelled"))
            )
            .values(status="failed", failure_reason=reason, finished_at=func.now())
        )


def _run_status(session_factory: sessionmaker[Session], run_id: Any) -> str:
    with session_factory() as s:
        status = s.scalar(select(ExperimentRun.status).where(ExperimentRun.id == run_id))
    assert status is not None
    return status


def _finalize(session_factory: sessionmaker[Session], run_id: Any) -> str:
    """All calls terminal -> completed with counters. Conditional, so racing workers agree."""
    from qurylys.db.research_models import LlmCallLedger

    with session_factory.begin() as s:
        counts = dict(
            s.execute(
                select(ModelCall.outcome, func.count())
                .where(ModelCall.experiment_run_id == run_id, ModelCall.status == "terminal")
                .group_by(ModelCall.outcome)
            ).all()
        )
        cost = s.scalar(
            select(func.coalesce(func.sum(LlmCallLedger.cost_usd), 0)).where(
                LlmCallLedger.experiment_run_id == run_id
            )
        )
        s.execute(
            update(ExperimentRun)
            .where(ExperimentRun.id == run_id, ExperimentRun.status == "in_progress")
            .values(
                status="completed",
                terminal_calls=sum(counts.values()),
                model_failed_calls=counts.get("invalid_json", 0) + counts.get("schema_error", 0),
                infra_failed_calls=counts.get("infra_failure", 0),
                cost_usd=Decimal(cost or 0),
                finished_at=func.now(),
            )
        )
    return _run_status(session_factory, run_id)


def execute_run(
    session_factory: sessionmaker[Session],
    run_id: Any,
    *,
    provider: LlmProvider,
    ledger: LedgerWriter,
    settings: RunnerSettings | None = None,
    max_calls: int | None = None,
    provider_for_seed: Callable[[int], LlmProvider] | None = None,
    output_validator: OutputValidator | None = None,
) -> RunSummary:
    """Execute pending calls in stored order until done, paused, cancelled, out of budget or
    `max_calls` reached (a Celery batch). Safe to call again at any time."""
    cfg = settings or RunnerSettings()
    summary = RunSummary()
    with session_factory() as s:
        run = s.get(ExperimentRun, run_id)
        assert run is not None
        config = s.get(ExperimentConfig, run.config_id)
        dataset = s.get(ResearchDataset, run.dataset_id)
        assert config is not None and dataset is not None
        status = run.status
        problems: list[str] = []
        if status in ("completed", "cancelled", "failed"):
            summary.status = status
            return summary
        if status in ("planned", "in_progress", "paused", "incomplete"):
            if run.kind == "final":
                problems += [f"frozen artifact mismatch: {d}" for d in verify_frozen(s, config)]
            if (
                provider.config.provider != config.provider
                or provider.config.model_id != config.model_id
            ):
                problems.append(
                    f"provider {provider.config.provider}/{provider.config.model_id} "
                    "does not match "
                    f"config {config.provider}/{config.model_id}"
                )
            if provider.is_hosted and not (config.hosted_opt_in and dataset.hosted_use_permitted):
                problems.append("hosted provider without hosted_opt_in / hosted_use_permitted")
        s.expunge_all()
    if problems:
        _fail(session_factory, run_id, "; ".join(problems))
        summary.status = "failed"
        return summary

    with session_factory.begin() as s:
        s.execute(
            update(ExperimentRun)
            .where(
                ExperimentRun.id == run_id,
                ExperimentRun.status.in_(("planned", "incomplete", "paused")),
            )
            .values(
                status="in_progress", started_at=func.coalesce(ExperimentRun.started_at, func.now())
            )
        )
        recover_orphans(s, run_id, older_than_s=cfg.orphan_timeout_s)

    while True:
        status = _run_status(session_factory, run_id)
        if status != "in_progress":
            summary.stopped_by = status if status in ("paused", "cancelled") else None
            break
        if max_calls is not None and summary.executed >= max_calls:
            summary.stopped_by = "max_calls"
            break
        with session_factory() as s:
            limit = cfg.chunk_size
            if max_calls is not None:
                limit = min(limit, max_calls - summary.executed)
            ids = list(
                s.scalars(
                    select(ModelCall.id)
                    .where(ModelCall.experiment_run_id == run_id, ModelCall.status == "pending")
                    .order_by(ModelCall.order_position)
                    .limit(limit)
                )
            )
        if not ids:
            break
        stop = False
        for cid in ids:
            if _run_status(session_factory, run_id) != "in_progress":
                break
            if (
                config.budget_cap_usd is not None
                and provider.is_hosted
                and (ledger.hosted_spend_usd() >= config.budget_cap_usd)
            ):
                stop = True
                summary.stopped_by = "budget"
                break
            result = execute_call(
                session_factory,
                cid,
                config,
                provider=provider,
                ledger=ledger,
                settings=cfg,
                provider_for_seed=provider_for_seed,
                output_validator=output_validator,
            )
            if result is CallResult.EXECUTED:
                summary.executed += 1
            elif result is CallResult.SKIPPED:
                summary.skipped += 1
            else:
                stop = True
                summary.stopped_by = "budget"
                break
        if stop:
            break

    with session_factory() as s:
        pending, started = (
            s.scalar(
                select(func.count()).where(
                    ModelCall.experiment_run_id == run_id, ModelCall.status == st
                )
            )
            or 0
            for st in ("pending", "started")
        )
    summary.remaining = pending + started
    if summary.stopped_by == "budget":
        with session_factory.begin() as s:
            s.execute(
                update(ExperimentRun)
                .where(ExperimentRun.id == run_id, ExperimentRun.status == "in_progress")
                .values(status="incomplete", failure_reason="budget cap reached")
            )
    elif summary.remaining == 0:
        _finalize(session_factory, run_id)
    summary.status = _run_status(session_factory, run_id)
    return summary
