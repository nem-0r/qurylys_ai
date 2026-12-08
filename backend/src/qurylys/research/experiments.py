"""Experiment configs and runs: creation, call-plan materialisation, control and progress."""

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session

from qurylys.db.ids import new_id
from qurylys.db.research_models import (
    ExperimentConfig,
    ExperimentRun,
    LlmCallLedger,
    ModelCall,
    ResearchDataset,
    ResearchSample,
    SampleVariant,
)
from qurylys.research.claim_lock import claim_lock_key
from qurylys.research.dataset import load_variant_refs, profile_dataset_issues
from qurylys.research.errors import (
    InvalidTransitionError,
    NotFoundError,
    ResearchError,
    RunRefusedError,
)
from qurylys.research.freeze import verify_frozen
from qurylys.research.limits import DEFAULT_LEASE_S as DEFAULT_LEASE_S
from qurylys.research.limits import validate_lease
from qurylys.research.plan import (
    PlannedCall,
    build_call_plan,
    derive_seed,
    expected_calls,
    render_prompt,
    validate_template,
)
from qurylys.research.protocol import (
    PROFILE_PARAM_KEY,
    UnknownProfileError,
    get_profile,
    profile_for_config,
    run_problems,
)

TERMINAL_RUN_STATUSES = ("completed", "failed", "cancelled")


def create_config(
    session: Session,
    *,
    name: str,
    prompt_version: str,
    provider: str,
    model_id: str,
    prompt_template_text: Mapping[str, Any],
    output_schema: Mapping[str, Any],
    params: Mapping[str, Any] | None = None,
    path: str = "A",
    is_hosted: bool = False,
    hosted_opt_in: bool = False,
    model_version: str | None = None,
    model_digest: str | None = None,
    glossary_id: Any = None,
    derived_from_id: Any = None,
    budget_cap_usd: Decimal | None = None,
    repetitions: int = 3,
    bootstrap_resamples: int = 2000,
    protocol_profile: str | None = None,
) -> ExperimentConfig:
    """Draft config. Seeds are derived from pre-registered strings (D23), never chosen.

    ``protocol_profile`` records the profile the draft is meant for in
    ``params.protocol_profile`` (pilot runs of the draft then follow it; the freeze must agree
    with it)."""
    problems = validate_template(prompt_template_text)
    if problems:
        raise ResearchError("invalid prompt template", details=problems)
    params = dict(params or {})
    if protocol_profile is not None:
        stated = params.get(PROFILE_PARAM_KEY)
        if stated is not None and stated != protocol_profile:
            raise ResearchError(
                f"protocol_profile {protocol_profile!r} != params.{PROFILE_PARAM_KEY} {stated!r}"
            )
        params[PROFILE_PARAM_KEY] = protocol_profile
    if PROFILE_PARAM_KEY in params:
        try:
            get_profile(params[PROFILE_PARAM_KEY])
        except (UnknownProfileError, TypeError) as exc:
            raise ResearchError(f"protocol profile: {exc}") from exc
    if derived_from_id is not None and session.get(ExperimentConfig, derived_from_id) is None:
        raise NotFoundError("derived_from config not found")
    config = ExperimentConfig(
        name=name,
        path=path,
        provider=provider,
        model_id=model_id,
        model_version=model_version,
        model_digest=model_digest,
        is_hosted=is_hosted,
        hosted_opt_in=hosted_opt_in,
        params=params,
        prompt_version=prompt_version,
        prompt_template_text=dict(prompt_template_text),
        output_schema=dict(output_schema),
        glossary_id=glossary_id,
        derived_from_id=derived_from_id,
        call_order_seed=derive_seed(name, "order"),
        model_seed=derive_seed(name, "model"),
        bootstrap_seed=derive_seed(name, "bootstrap"),
        bootstrap_resamples=bootstrap_resamples,
        repetitions=repetitions,
        budget_cap_usd=budget_cap_usd,
    )
    session.add(config)
    session.flush()
    return config


def _chain(session: Session, config: ExperimentConfig) -> list[Any]:
    ids: list[Any] = []
    cur: ExperimentConfig | None = config
    while cur is not None and cur.id not in ids:
        ids.append(cur.id)
        cur = session.get(ExperimentConfig, cur.derived_from_id) if cur.derived_from_id else None
    return ids


def pilots_with_output_mode_fallback(session: Session, config_ids: list[Any]) -> list[Any]:
    """Ids of pilot runs of ``config_ids`` with at least one attempt whose ledger row recorded
    a json_schema -> json_object fallback (``config.output_mode.schema_fallback_used``)."""
    if not config_ids:
        return []
    return list(
        session.scalars(
            select(ExperimentRun.id)
            .join(LlmCallLedger, LlmCallLedger.experiment_run_id == ExperimentRun.id)
            .where(
                ExperimentRun.kind == "pilot",
                ExperimentRun.config_id.in_(config_ids),
                LlmCallLedger.config.contains({"output_mode": {"schema_fallback_used": True}}),
            )
            .distinct()
            .order_by(ExperimentRun.id)
        )
    )


def create_run(session: Session, config_id: Any, dataset_id: Any, kind: str) -> ExperimentRun:
    """Create a run and pre-insert every planned model_call row. Caller commits.

    Refusals (BP-09 F2/F5): final needs a frozen, intact config bound to this dataset, a frozen
    valid dataset and a completed pilot in the derivation chain; hosted needs both opt-ins.
    """
    config = session.get(ExperimentConfig, config_id)
    dataset = session.get(ResearchDataset, dataset_id)
    if config is None or dataset is None:
        raise NotFoundError("config or dataset not found")
    if config.path != "A":
        raise RunRefusedError(
            "This runner accepts Path A verified-text inputs only; "
            "Path B requires a dedicated PDF/OCR/VLM protocol"
        )
    if kind not in ("pilot", "final"):
        raise RunRefusedError(f"unknown run kind {kind!r}")
    allowed = {"pilot": ("pilot", "synthetic"), "final": ("final", "synthetic")}[kind]
    if dataset.kind not in allowed:
        raise RunRefusedError(f"{kind} run requires a dataset of kind {' or '.join(allowed)}")
    if config.is_hosted and not (config.hosted_opt_in and dataset.hosted_use_permitted):
        raise RunRefusedError(
            "hosted run requires config.hosted_opt_in and dataset.hosted_use_permitted"
        )
    try:
        profile = profile_for_config(config)
    except UnknownProfileError as exc:
        raise RunRefusedError(f"protocol profile: {exc}") from exc
    if profile.status == "thesis":
        # Structural conformance for EVERY run kind, so even a pilot never scores a field or
        # a BoQ row count the profile excludes (product_default keeps its previous behaviour).
        issues = profile_dataset_issues(session, dataset.id, profile)
        if issues:
            raise RunRefusedError(
                f"dataset does not conform to protocol {profile.id}",
                details=[f"{i.code}: {i.message} [{i.sample_ref}]" for i in issues],
            )

    if kind == "final":
        problems: list[str] = []
        if config.status != "frozen":
            problems.append("config is not frozen")
        else:
            problems.extend(
                f"frozen artifact mismatch: {d}" for d in verify_frozen(session, config)
            )
            bound = (config.freeze_manifest or {}).get("dataset")
            if not bound or bound.get("dataset_id") != str(dataset.id):
                problems.append("config was not frozen against this dataset")
        if dataset.frozen_at is None:
            problems.append("dataset is not frozen")
        pilot_done = session.scalar(
            select(func.count())
            .select_from(ExperimentRun)
            .where(
                ExperimentRun.kind == "pilot",
                ExperimentRun.status == "completed",
                ExperimentRun.config_id.in_(_chain(session, config)),
            )
        )
        if not pilot_done:
            problems.append("no completed pilot run in the config derivation chain")
        fallback_pilots = pilots_with_output_mode_fallback(session, _chain(session, config))
        if fallback_pilots:
            problems.append(
                "pilot run(s) in the config derivation chain switched output mode "
                "(llm_call_ledger.config.output_mode.schema_fallback_used = true): "
                + ", ".join(str(r) for r in fallback_pilots)
                + "; the final run would use a different treatment than its pilot"
            )
        existing = session.scalar(
            select(func.count())
            .select_from(ExperimentRun)
            .where(
                ExperimentRun.kind == "final",
                ExperimentRun.config_id == config.id,
                ExperimentRun.status != "cancelled",
            )
        )
        if existing:
            problems.append("a final run already exists for this config")
        if problems:
            raise RunRefusedError("final run refused", details=problems)

    refs = load_variant_refs(session, dataset.id)
    if not refs:
        raise RunRefusedError("dataset has no variants")
    try:
        plan = build_call_plan(refs, config.repetitions, config.call_order_seed)
    except ValueError as exc:
        raise RunRefusedError(f"dataset incomplete: {exc}") from exc
    n_samples = len({r.sample_ref for r in refs})
    assert len(plan) == expected_calls(n_samples, config.repetitions)
    planned_problems = run_problems(profile, kind, len(plan))
    if planned_problems:
        raise RunRefusedError("run refused by protocol profile", details=planned_problems)

    run = ExperimentRun(
        config_id=config.id, dataset_id=dataset.id, kind=kind, planned_calls=len(plan)
    )
    session.add(run)
    session.flush()
    _insert_plan(session, run, config, plan)
    return run


def _insert_plan(
    session: Session, run: ExperimentRun, config: ExperimentConfig, plan: list[PlannedCall]
) -> None:
    texts = dict(
        session.execute(
            select(SampleVariant.id, SampleVariant.text)
            .join(ResearchSample, ResearchSample.id == SampleVariant.sample_id)
            .where(ResearchSample.dataset_id == run.dataset_id)
        ).all()
    )
    rows = []
    for call in plan:
        rendered = render_prompt(
            config.prompt_template_text,
            config.output_schema,
            call.variant.doc_type,
            texts[call.variant.variant_id],
        )
        rows.append(
            {
                "id": new_id(),
                "experiment_run_id": run.id,
                "sample_variant_id": call.variant.variant_id,
                "repetition_index": call.repetition_index,
                "order_position": call.order_position,
                "model_seed_used": config.model_seed + call.repetition_index,
                "rendered_prompt_text": rendered.text,
                "rendered_prompt_sha256": rendered.sha256,
                "status": "pending",
                "attempts": 0,
            }
        )
    for i in range(0, len(rows), 500):
        session.execute(insert(ModelCall), rows[i : i + 500])


# --- control ------------------------------------------------------------------------------


def _get_run(session: Session, run_id: Any) -> ExperimentRun:
    run = session.get(ExperimentRun, run_id)
    if run is None:
        raise NotFoundError("run not found")
    return run


def _transition(
    session: Session, run_id: Any, allowed: tuple[str, ...], new: str, *, reason: str | None = None
) -> ExperimentRun:
    result = session.execute(
        update(ExperimentRun)
        .where(ExperimentRun.id == run_id, ExperimentRun.status.in_(allowed))
        .values(status=new, failure_reason=reason)
    )
    run = _get_run(session, run_id)
    session.refresh(run)
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise InvalidTransitionError(f"cannot move run from {run.status} to {new}")
    return run


def pause_run(session: Session, run_id: Any) -> ExperimentRun:
    return _transition(session, run_id, ("in_progress",), "paused")


def cancel_run(session: Session, run_id: Any) -> ExperimentRun:
    """Cancelled runs keep all rows (never deleted); pending calls simply never execute."""
    return _transition(
        session, run_id, ("planned", "in_progress", "paused", "incomplete"), "cancelled"
    )


ORPHAN_NOTE = (
    "orphaned attempt: the worker was lost after persisting the attempt and before its result "
    "was recorded; the request may have been sent and billed (cost unknown)"
)


def recover_orphans(
    session: Session, run_id: Any, *, older_than_s: float = 0.0, force: bool = False
) -> int:
    """Return calls whose claim lease expired (worker died) to 'pending'.

    Attempts are persisted before each request, so an orphan's attempts stay counted (the
    retry budget is never reset). Attempts without a ledger row (lost between request and
    commit) get an explicit `infra_failure` ledger row, so every attempt is accounted for.
    Normal recovery skips live advisory locks even beyond the timestamp lease. ``force``
    bypasses that protection: the operator assumes the worker is gone and accepts possible
    duplicated remote work/billing if that assumption is wrong. Claim tokens still fence writes.
    """
    rows = session.execute(
        select(ModelCall.id, ModelCall.attempts, ModelCall.claim_token)
        .where(
            ModelCall.experiment_run_id == run_id,
            ModelCall.status == "started",
            ModelCall.started_at <= func.now() - func.make_interval(0, 0, 0, 0, 0, 0, older_than_s),
        )
        .with_for_update()
    ).all()
    if not rows:
        return 0
    run = session.get(ExperimentRun, run_id)
    config = session.get(ExperimentConfig, run.config_id) if run else None
    recoverable: list[Any] = []
    for call_id, attempts, claim_token in rows:
        # The age alone cannot distinguish a dead worker from a live slow HTTP
        # response. This transaction owns both the lock check and fenced reset.
        if (
            not force
            and claim_token is not None
            and not session.scalar(
                select(func.pg_try_advisory_xact_lock(claim_lock_key(claim_token)))
            )
        ):
            continue
        recoverable.append(call_id)
        recorded = (
            session.scalar(
                select(func.count())
                .select_from(LlmCallLedger)
                .where(
                    LlmCallLedger.model_call_id == call_id,
                    LlmCallLedger.outcome != "budget_refused",
                )
            )
            or 0
        )
        for attempt_no in range(recorded + 1, int(attempts or 0) + 1):
            session.add(
                LlmCallLedger(
                    purpose="research",
                    model_call_id=call_id,
                    experiment_run_id=run_id,
                    provider=config.provider if config else "unknown",
                    model_id=config.model_id if config else "unknown",
                    is_hosted=bool(config and config.is_hosted),
                    attempt_no=attempt_no,
                    outcome="infra_failure",
                    failure_kind="infra",
                    error=ORPHAN_NOTE,
                    config={},
                )
            )
    result = session.execute(
        update(ModelCall)
        .where(ModelCall.id.in_(recoverable), ModelCall.status == "started")
        .values(status="pending")
    )
    return int(result.rowcount)  # type: ignore[attr-defined]


def resume_run(
    session: Session, run_id: Any, *, force: bool = False, lease_s: float = DEFAULT_LEASE_S
) -> ExperimentRun:
    """Resume a run. Only claims whose lease has expired are returned to 'pending': a live
    worker's call is never re-issued (it would be a second billed request). `force=True` is the
    explicit operator override that assumes no worker is alive (every 'started' call = orphan),
    bypassing the live advisory lock as well; it cannot promise at-most-once remote billing."""
    if not force:
        validate_lease(lease_s)
    run = _transition(session, run_id, ("paused", "incomplete", "in_progress"), "in_progress")
    recover_orphans(session, run_id, older_than_s=0.0 if force else lease_s, force=force)
    return run


# --- progress -----------------------------------------------------------------------------


def run_progress(session: Session, run_id: Any) -> dict[str, Any]:
    run = _get_run(session, run_id)
    by_status = dict(
        session.execute(
            select(ModelCall.status, func.count())
            .where(ModelCall.experiment_run_id == run_id)
            .group_by(ModelCall.status)
        ).all()
    )
    by_outcome = dict(
        session.execute(
            select(ModelCall.outcome, func.count())
            .where(ModelCall.experiment_run_id == run_id, ModelCall.status == "terminal")
            .group_by(ModelCall.outcome)
        ).all()
    )
    cost = session.scalar(
        select(func.coalesce(func.sum(LlmCallLedger.cost_usd), 0)).where(
            LlmCallLedger.experiment_run_id == run_id
        )
    )
    return {
        "run_id": str(run.id),
        "kind": run.kind,
        "status": run.status,
        "failure_reason": run.failure_reason,
        "planned_calls": run.planned_calls,
        "by_status": {s: by_status.get(s, 0) for s in ("pending", "started", "terminal")},
        "by_outcome": {str(k): v for k, v in by_outcome.items()},
        "cost_usd": str(Decimal(cost or 0)),
    }
