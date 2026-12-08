"""Idempotent, resumable research runner (BP-09).

Guarantees
- Every planned call is a pre-inserted `model_call` row (unique per run/variant/repetition).
- A call is claimed by a conditional UPDATE pending -> started that stamps a fresh
  `claim_token` (uuid, gen_random_uuid). That token is the claim's **fencing token**: every
  later attempt bump, terminal write and release of the claim matches on it, so a stale
  worker whose call was recovered and re-claimed can never finish or release the new claim.
- Attempts are persisted (attempts + 1) *before* the provider request. The retry budget is
  the frozen policy minus the durable attempt count, so resume/orphan recovery never grants
  extra attempts (RD §12 D21).
- The terminal write and the ledger row of the attempt that produced it are committed in ONE
  transaction: a recorded model failure is always terminal, so it is never re-sampled, and a
  recorded result is never lost. A stale worker's result is still written to the ledger
  (billed), marked as not used.
- Model failures (invalid JSON, schema error) are results and are NEVER retried.
- Every effective invocation setting (model identity, temperature, top_p, max tokens, extra,
  per-call seed `model_seed + r`) is derived from the frozen config; a provider reporting
  anything else is refused before any request.
- A budget refusal stops the run as `incomplete`; the refused call returns to `pending`.
"""

import json
import logging
import time
import uuid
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
from qurylys.evaluation.scoring import classify_output
from qurylys.inference.base import (
    BudgetExceededError,
    CallPurpose,
    FailureKind,
    HeldReservation,
    LedgerEntry,
    LedgerWriter,
    LlmCallError,
    LlmProvider,
    ModelConfig,
    OutputModeFallbackRefusedError,
    StructuredRequest,
)
from qurylys.research.claim_lock import live_call_lock
from qurylys.research.errors import ModelIdentityError, ResearchError
from qurylys.research.experiments import DEFAULT_LEASE_S, recover_orphans
from qurylys.research.freeze import verify_frozen
from qurylys.research.invocation import (
    invocation_config,
    invocation_mismatch,
    retry_policy,
)
from qurylys.research.ledger import ledger_row, lock_budget, release_in_session
from qurylys.research.limits import validate_lease
from qurylys.research.plan import build_call_plan as build_call_plan  # re-export

log = logging.getLogger(__name__)

OutputValidator = Callable[[str, dict[str, Any]], str | None]
"""(doc_type, parsed_json) -> error message if the output violates the schema, else None."""
ProviderFactory = Callable[[ModelConfig], LlmProvider]
"""Exact per-call ModelConfig -> provider configured with exactly that config."""


class InvocationMismatchError(ResearchError):
    slug = "invocation-mismatch"
    status = 409


class OutputModeRefusedError(InvocationMismatchError):
    """Strict output mode refused a json_schema -> json_object fallback. The run is aborted
    (``execute_run`` -> ``_fail``) with a reason starting ``output_mode_fallback_refused``; the
    call goes back to ``pending`` (never terminal, never scored as invalid_json)."""

    slug = "output-mode-fallback-refused"


@dataclass
class RunnerSettings:
    """Operational knobs only. The retry policy (attempts, backoff) comes from the frozen
    config (`params.retry`), never from here."""

    sleep: Callable[[float], None] = time.sleep
    orphan_timeout_s: float = DEFAULT_LEASE_S
    chunk_size: int = 50

    def __post_init__(self) -> None:
        validate_lease(self.orphan_timeout_s)


class CallResult(StrEnum):
    EXECUTED = "executed"
    SKIPPED = "skipped"  # not pending: already claimed or terminal
    BUDGET_STOP = "budget_stop"


@dataclass
class RunSummary:
    executed: int = 0
    skipped: int = 0
    remaining: int = 0
    pending: int = 0
    started: int = 0  # claimed by a (possibly dead) worker; recovered after the lease expires
    status: str = ""
    stopped_by: str | None = None  # paused | cancelled | budget | max_calls | None


@dataclass
class _Claim:
    call_id: Any
    run_id: Any
    token: uuid.UUID  # model_call.claim_token of this claim = fencing token
    attempts: int  # durable attempt count at claim time (orphaned attempts included)
    request: StructuredRequest
    doc_type: str
    seed: int | None


def _claim(
    session_factory: sessionmaker[Session],
    call_id: Any,
    config: ExperimentConfig,
    *,
    claim_token: uuid.UUID | None = None,
) -> _Claim | None:
    with session_factory.begin() as s:
        got = s.execute(
            update(ModelCall)
            .where(ModelCall.id == call_id, ModelCall.status == "pending")
            .values(
                status="started",
                started_at=func.clock_timestamp(),
                claim_token=claim_token or uuid.uuid4(),
            )
            .returning(
                ModelCall.experiment_run_id,
                ModelCall.rendered_prompt_text,
                ModelCall.model_seed_used,
                ModelCall.sample_variant_id,
                ModelCall.claim_token,
                ModelCall.attempts,
            )
        ).first()
        if got is None:
            return None
        run_id, rendered, seed, variant_id, token, attempts = got
        doc_type = s.scalar(
            select(ResearchSample.doc_type)
            .join(SampleVariant, SampleVariant.sample_id == ResearchSample.id)
            .where(SampleVariant.id == variant_id)
        )
    assert doc_type is not None and token is not None
    payload = json.loads(rendered)
    schema = (config.output_schema or {}).get(doc_type, {})
    request = StructuredRequest(
        system=payload["system"], user=payload["user"], json_schema=schema, schema_name=doc_type
    )
    return _Claim(call_id, run_id, token, int(attempts or 0), request, doc_type, seed)


def _fenced(claim: _Claim) -> Any:
    return (
        (ModelCall.id == claim.call_id)
        & (ModelCall.status == "started")
        & (ModelCall.claim_token == claim.token)
    )


def _bump_attempt(session_factory: sessionmaker[Session], claim: _Claim) -> int | None:
    """Persist the attempt BEFORE the request; None = claim lost (fenced out)."""
    with session_factory.begin() as s:
        return s.scalar(
            update(ModelCall)
            .where(_fenced(claim))
            .values(attempts=ModelCall.attempts + 1)
            .returning(ModelCall.attempts)
        )


def _mark_terminal(s: Session, claim: _Claim, values: dict[str, Any]) -> bool:
    result = s.execute(
        update(ModelCall)
        .where(_fenced(claim))
        .values(status="terminal", finished_at=func.now(), **values)
    )
    return bool(result.rowcount)  # type: ignore[attr-defined]


def response_output_mode(resp: Any) -> dict[str, Any] | None:
    """Effective output-mode metadata of a response (None for providers without the concept,
    e.g. the mock). Persisted per attempt in ``llm_call_ledger.config["output_mode"]``."""
    fn = getattr(resp, "output_mode_metadata", None)
    meta = fn() if callable(fn) else None
    return dict(meta) if isinstance(meta, dict) else None


def response_provider_identity(resp: Any) -> dict[str, Any] | None:
    """Provider request id and served model name of a response (A7: record the model and the
    raw exchange). None when the provider reports neither (e.g. the mock). Persisted per attempt
    in ``llm_call_ledger.config["provider_response"]``."""
    ident = {
        "request_id": getattr(resp, "provider_request_id", None),
        "model": getattr(resp, "provider_model", None),
    }
    return ident if any(v is not None for v in ident.values()) else None


def _commit_attempt(
    session_factory: sessionmaker[Session],
    claim: _Claim,
    entry: LedgerEntry | None,
    terminal: dict[str, Any] | None,
    held: HeldReservation | None = None,
) -> bool:
    """One transaction: (optional) fenced terminal write + the attempt's ledger row.

    Returns False if the claim was lost; the ledger row is then still written (the attempt
    happened and may be billed) and marked as not used.
    """
    with session_factory.begin() as s:
        if held is not None:
            lock_budget(s)  # ledger row + release become visible to reserve() together
        won = _mark_terminal(s, claim, terminal) if terminal is not None else True
        if entry is not None:
            if not won:
                note = "stale claim: call was recovered and re-claimed; result not used"
                entry = entry.model_copy(
                    update={"error": f"{note}; {entry.error}" if entry.error else note}
                )
            s.add(ledger_row(entry))
        if held is not None:
            s.flush()
            release_in_session(s, held.id)
    return won


def _release(
    session_factory: sessionmaker[Session],
    claim: _Claim,
    entry: LedgerEntry | None,
    held: HeldReservation | None = None,
    *,
    keep_attempt: bool = False,
) -> None:
    """Budget refusal / refused invocation: no request was made, so the attempt does not count.
    ``keep_attempt`` (strict output-mode refusal): a request WAS sent, so the attempt stays
    counted and its ledger row is written, but the call returns to ``pending``, unscored."""
    with session_factory.begin() as s:
        if held is not None:
            lock_budget(s)
        attempts = ModelCall.attempts if keep_attempt else func.greatest(ModelCall.attempts - 1, 0)
        s.execute(
            update(ModelCall).where(_fenced(claim)).values(status="pending", attempts=attempts)
        )
        if entry is not None:
            s.add(ledger_row(entry))
        if held is not None:
            s.flush()
            release_in_session(s, held.id)


def _take_held(provider: Any) -> HeldReservation | None:
    take = getattr(provider, "take_held_reservation", None)
    held: HeldReservation | None = take() if callable(take) else None
    return held


def _charge(held: HeldReservation | None, possibly_billed: bool) -> Decimal | None:
    """Pessimistic charge for an attempt that may have been billed (Codex round-2 #3)."""
    return held.estimate_usd if (held is not None and possibly_billed) else None


def _unclaim(session_factory: sessionmaker[Session], claim: _Claim) -> None:
    """Return a claim that never bumped an attempt (refused before any request)."""
    with session_factory.begin() as s:
        s.execute(update(ModelCall).where(_fenced(claim)).values(status="pending"))


def execute_call(
    session_factory: sessionmaker[Session],
    call_id: Any,
    config: ExperimentConfig,
    *,
    provider_factory: ProviderFactory,
    ledger: LedgerWriter,
    settings: RunnerSettings,
    output_validator: OutputValidator | None = None,
) -> CallResult:
    validate_lease(settings.orphan_timeout_s)
    # Lock this fresh claim token before publishing it in the conditional UPDATE.
    # Force-resume may replace A with B while A is still alive: B owns a distinct
    # liveness lock and A's eventual unlock/result cannot affect B's protection.
    claim_token = uuid.uuid4()
    with live_call_lock(session_factory, claim_token) as acquired:
        if not acquired:
            return CallResult.SKIPPED
        return _execute_call_locked(
            session_factory,
            call_id,
            config,
            provider_factory=provider_factory,
            ledger=ledger,
            settings=settings,
            output_validator=output_validator,
            claim_token=claim_token,
        )


def _execute_call_locked(
    session_factory: sessionmaker[Session],
    call_id: Any,
    config: ExperimentConfig,
    *,
    provider_factory: ProviderFactory,
    ledger: LedgerWriter,
    settings: RunnerSettings,
    output_validator: OutputValidator | None = None,
    claim_token: uuid.UUID,
) -> CallResult:
    claim = _claim(session_factory, call_id, config, claim_token=claim_token)
    if claim is None:
        return CallResult.SKIPPED
    try:
        expected = invocation_config(config, claim.seed)
        active = provider_factory(expected)
        diff = invocation_mismatch(expected, active.config)
    except Exception:
        _unclaim(session_factory, claim)
        raise
    if diff:
        _unclaim(session_factory, claim)
        raise InvocationMismatchError(
            "provider invocation settings differ from the frozen config",
            details=[
                f"{k}: frozen {getattr(expected, k)!r} != provider {getattr(active.config, k)!r}"
                for k in diff
            ],
        )
    schema = (config.output_schema or {}).get(claim.doc_type) or None
    max_attempts, backoff = retry_policy(config)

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

    last_error = "no attempt left under the frozen retry policy (orphaned attempts count)"
    attempts = claim.attempts
    while attempts < max_attempts:
        bumped = _bump_attempt(session_factory, claim)
        if bumped is None:  # claim lost (recovered and re-claimed): stand down
            return CallResult.SKIPPED
        attempts = bumped
        try:
            resp = active.complete_structured(claim.request)
        except ModelIdentityError as exc:  # nothing was sent: the attempt does not count
            _release(session_factory, claim, None, _take_held(active))
            raise InvocationMismatchError(str(exc)) from exc
        except OutputModeFallbackRefusedError as exc:
            # Strict output mode (thesis profile): not a model result and not retryable.
            held = _take_held(active)
            _release(
                session_factory,
                claim,
                entry(
                    attempts,
                    "infra_failure",
                    failure_kind=FailureKind.INFRA,
                    error=str(exc),
                    cost_usd=_charge(held, exc.possibly_billed),
                ),
                held,
                keep_attempt=True,
            )
            raise OutputModeRefusedError(str(exc)) from exc
        except BudgetExceededError as exc:
            _release(
                session_factory,
                claim,
                entry(attempts, "budget_refused", failure_kind=FailureKind.INFRA, error=str(exc)),
                _take_held(active),
            )
            return CallResult.BUDGET_STOP
        except LlmCallError as exc:
            held = _take_held(active)
            charged = _charge(held, exc.possibly_billed)
            if exc.kind is FailureKind.MODEL:
                _commit_attempt(
                    session_factory,
                    claim,
                    entry(
                        attempts,
                        "model_failure",
                        failure_kind=exc.kind,
                        error=str(exc),
                        cost_usd=charged,
                    ),
                    {"outcome": "schema_error", "failure_kind": "model", "error": str(exc)},
                    held,
                )
                return CallResult.EXECUTED
            last_error = str(exc)
            if not _commit_attempt(
                session_factory,
                claim,
                entry(
                    attempts,
                    "infra_failure",
                    failure_kind=exc.kind,
                    error=last_error,
                    cost_usd=charged,
                ),
                None,
                held,
            ):
                return CallResult.SKIPPED
        except Exception as exc:  # adapter bug / unknown error: treat as infra, keep the text
            held = _take_held(active)
            last_error = f"{type(exc).__name__}: {exc}"
            _commit_attempt(
                session_factory,
                claim,
                entry(
                    attempts,
                    "infra_failure",
                    failure_kind=FailureKind.INFRA,
                    error=last_error,
                    cost_usd=_charge(held, True),  # unknown whether it was billed: charge
                ),
                None,
                held,
            )
        else:
            held = _take_held(active)
            # Outcome from the raw text against the frozen schema (same rule as the scorer).
            outcome, err = classify_output(claim.doc_type, resp.raw_text, schema)
            if outcome == "ok" and output_validator is not None:
                err = output_validator(claim.doc_type, resp.parsed or {})
                if err:
                    outcome = "schema_error"
            kind = "none" if outcome == "ok" else "model"
            cost = resp.cost_usd
            if cost is None:
                cost = _charge(held, True)  # hosted response without usage: pessimistic
            _commit_attempt(
                session_factory,
                claim,
                entry(
                    attempts,
                    "ok" if outcome == "ok" else "model_failure",
                    failure_kind=FailureKind.MODEL if kind == "model" else None,
                    error=err,
                    input_tokens=resp.input_tokens,
                    output_tokens=resp.output_tokens,
                    cost_usd=cost,
                    latency_ms=resp.latency_ms,
                    output_mode=response_output_mode(resp),
                    provider_response=response_provider_identity(resp),
                ),
                {
                    "outcome": outcome,
                    "failure_kind": kind,
                    "finish_reason": resp.finish_reason,
                    "raw_text": resp.raw_text,
                    "parsed_output": resp.parsed,
                    "error": err,
                },
                held,
            )
            return CallResult.EXECUTED
        if attempts < max_attempts:
            settings.sleep(backoff * 2 ** (attempts - 1))
    _commit_attempt(
        session_factory,
        claim,
        None,
        {"outcome": "infra_failure", "failure_kind": "infra", "error": last_error},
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
    provider_factory: ProviderFactory,
    ledger: LedgerWriter,
    settings: RunnerSettings | None = None,
    max_calls: int | None = None,
    output_validator: OutputValidator | None = None,
) -> RunSummary:
    """Execute pending calls in stored order until done, paused, cancelled, out of budget or
    `max_calls` reached (a Celery batch). Safe to call again at any time."""
    cfg = settings or RunnerSettings()
    validate_lease(cfg.orphan_timeout_s)
    summary = RunSummary()
    provider: LlmProvider | None = None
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
        if config.path != "A":
            # A legacy Path B flag must never turn verified text into a purported
            # PDF/OCR/VLM experiment. Fail before even constructing a provider.
            s.expunge_all()
            s.rollback()
            _fail(
                session_factory,
                run_id,
                "Path A runner cannot execute Path B; a dedicated PDF/OCR/VLM protocol is required",
            )
            summary.status = "failed"
            return summary
        if run.kind == "final":
            problems += [f"frozen artifact mismatch: {d}" for d in verify_frozen(s, config)]
        try:  # pre-flight: identity + effective params for repetition 0 (checked per call too)
            expected = invocation_config(config, config.model_seed)
            provider = provider_factory(expected)
            problems += [
                f"provider {k} {getattr(provider.config, k)!r} does not match "
                f"config {getattr(expected, k)!r}"
                for k in invocation_mismatch(expected, provider.config)
            ]
        except Exception as exc:
            problems.append(f"cannot build provider from the frozen config: {exc}")
        if (
            provider is not None
            and provider.is_hosted
            and not (config.hosted_opt_in and dataset.hosted_use_permitted)
        ):
            problems.append("hosted provider without hosted_opt_in / hosted_use_permitted")
        s.expunge_all()
    if problems or provider is None:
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
            try:
                result = execute_call(
                    session_factory,
                    cid,
                    config,
                    provider_factory=provider_factory,
                    ledger=ledger,
                    settings=cfg,
                    output_validator=output_validator,
                )
            except InvocationMismatchError as exc:
                _fail(session_factory, run_id, str(exc))
                summary.status = "failed"
                return summary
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
    summary.pending, summary.started = pending, started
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
