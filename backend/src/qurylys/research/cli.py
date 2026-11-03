"""`qurylys-research`: operator CLI for the Path A research pipeline.

    import-dataset <dir> | validate <dataset> [--freeze] | freeze <config.json>
    run <config_id> --kind pilot|final --provider mock|ollama|hosted [--dataset D] [--dry-run]
    status <run_id> | score <run_id> | analyze <run_id> | export <run_id>

Exit codes: 0 ok, 1 domain refusal / invalid dataset, 2 usage or safety refusal.
"""

import argparse
import json
import platform
import sys
import uuid
from collections.abc import Callable, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from qurylys.core.config import Settings, get_settings
from qurylys.db.research_models import ExperimentConfig, ResearchDataset, SampleVariant
from qurylys.evaluation.normalize import NORMALIZATION_VERSION, normalization_sha256
from qurylys.evaluation.scoring import scoring_sha256
from qurylys.inference.base import (
    LedgerEntry,
    LlmProvider,
    LlmResponse,
    ModelConfig,
    StructuredRequest,
)
from qurylys.inference.factory import build_guarded_provider, build_provider
from qurylys.inference.mock import MockLlm
from qurylys.research import experiments as svc
from qurylys.research.analysis import run_analysis
from qurylys.research.dataset import (
    freeze_dataset,
    import_dataset,
    load_variant_refs,
    validate_dataset,
)
from qurylys.research.errors import NotFoundError, ResearchError
from qurylys.research.freeze import FreezeInputs, freeze_config
from qurylys.research.ledger import DbLedgerWriter
from qurylys.research.plan import build_call_plan, render_prompt
from qurylys.research.prompts import build_output_schema, build_template, validate_output
from qurylys.research.runner import RunnerSettings, execute_run
from qurylys.research.scoring_stage import score_run
from qurylys.research.tasks import register_provider_factory

PROVIDER_FOR_KIND = {"mock": "mock", "ollama": "ollama", "hosted": "openai_compatible"}
DEFAULT_PARAMS: dict[str, Any] = {"temperature": 0.0, "top_p": 1.0, "max_output_tokens": 2048}

ProviderOverride = Callable[[ExperimentConfig], LlmProvider]


class CliError(Exception):
    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


# --- helpers ------------------------------------------------------------------------------


def _emit(obj: Any) -> None:
    print(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False, default=str))


def _uuid(text: str, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(text)
    except ValueError as exc:
        raise CliError(f"{what} must be a UUID: {text!r}", 2) from exc


def resolve_dataset(session: Session, ref: str) -> ResearchDataset:
    """UUID, `name:version` or `name` (latest version)."""
    try:
        found = session.get(ResearchDataset, uuid.UUID(ref))
    except ValueError:
        name, _, ver = ref.partition(":")
        q = select(ResearchDataset).where(ResearchDataset.name == name)
        q = q.where(ResearchDataset.version == int(ver)) if ver else q
        found = session.scalars(q.order_by(ResearchDataset.version.desc())).first()
    if found is None:
        raise NotFoundError(f"dataset not found: {ref}")
    return found


def model_config_for(config: ExperimentConfig) -> ModelConfig:
    p = config.params or {}
    return ModelConfig(
        provider=config.provider,
        model_id=config.model_id,
        model_version=config.model_version,
        temperature=float(p.get("temperature", 0.0)),
        top_p=float(p.get("top_p", 1.0)),
        max_output_tokens=int(p.get("max_output_tokens", 2048)),
        timeout_s=float(p.get("timeout_s", 120.0)),
        extra=dict(p.get("extra", {})),
    )


class _DefaultMock:
    """Offline plumbing smoke: answers every call with an all-null record (scores as missing)."""

    def __init__(self, cfg: ModelConfig) -> None:
        self._inner = MockLlm(cfg)

    @property
    def config(self) -> ModelConfig:
        return self._inner.config

    @property
    def is_hosted(self) -> bool:
        return False

    def complete_structured(self, request: StructuredRequest) -> LlmResponse:
        self._inner.enqueue({"lines": []} if request.schema_name == "boq" else {})
        return self._inner.complete_structured(request)


class _SpendOnlyLedger:
    """BudgetGuard reads spend from the DB but does not write: the runner already records every
    attempt (with run/call ids); a second writer would double-count hosted spend."""

    def __init__(self, real: DbLedgerWriter) -> None:
        self._real = real

    def record(self, entry: LedgerEntry) -> None:
        return None

    def hosted_spend_usd(self) -> Decimal:
        return self._real.hosted_spend_usd()


class _CostFilling:
    """Hosted response without usage -> charge the guard's pessimistic estimate, so the ledger
    (and therefore the budget cap) never sees a free hosted call."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    @property
    def config(self) -> ModelConfig:
        cfg: ModelConfig = self._inner.config
        return cfg

    @property
    def is_hosted(self) -> bool:
        return bool(self._inner.is_hosted)

    def complete_structured(self, request: StructuredRequest) -> LlmResponse:
        resp: LlmResponse = self._inner.complete_structured(request)
        if resp.cost_usd is None and self.is_hosted:
            resp = resp.model_copy(update={"cost_usd": self._inner.estimate_cost_usd(request)})
        return resp


def build_providers(
    config: ExperimentConfig,
    kind: str,
    settings: Settings,
    ledger: DbLedgerWriter,
    *,
    confirmed_hosted: bool,
) -> tuple[LlmProvider, Callable[[int], LlmProvider]]:
    if PROVIDER_FOR_KIND[kind] != config.provider:
        raise CliError(f"--provider {kind} does not match config provider {config.provider!r}", 2)
    base = model_config_for(config)
    cache: dict[int, LlmProvider] = {}

    def make(cfg: ModelConfig) -> LlmProvider:
        if kind == "mock":
            return _DefaultMock(cfg)
        if kind == "ollama":
            return build_provider(cfg, settings)
        return _CostFilling(build_guarded_provider(cfg, settings, _SpendOnlyLedger(ledger)))

    if kind == "hosted":
        if not confirmed_hosted:
            raise CliError("hosted provider needs the explicit --i-confirm-hosted flag", 2)
        if not (config.is_hosted and config.hosted_opt_in):
            raise CliError("config must be is_hosted with hosted_opt_in", 2)
        if not settings.hosted_llm_enabled:
            raise CliError("hosted calls are disabled (QURYLYS_HOSTED_LLM_ENABLED)", 2)

    def for_seed(seed: int) -> LlmProvider:
        if seed not in cache:
            cache[seed] = make(base.model_copy(update={"seed": seed}))
        return cache[seed]

    return make(base), for_seed


# --- commands -----------------------------------------------------------------------------


def cmd_import(sf: sessionmaker[Session], a: argparse.Namespace) -> int:
    with sf.begin() as s:
        ds = import_dataset(s, Path(a.directory))
        _emit({"dataset_id": str(ds.id), "name": ds.name, "version": ds.version, "kind": ds.kind})
    return 0


def cmd_validate(sf: sessionmaker[Session], a: argparse.Namespace) -> int:
    with sf.begin() as s:
        ds = resolve_dataset(s, a.dataset)
        report = validate_dataset(s, ds.id)
        _emit(
            {
                "dataset_id": str(ds.id),
                "ok": report.ok,
                "counts": report.counts,
                "issues": [
                    {"code": i.code, "message": i.message, "sample": i.sample_ref}
                    for i in report.issues
                ],
                "agreement": {
                    k: {"n": v.n, "agreed": v.agreed, "percent": v.percent, "kappa": v.kappa}
                    for k, v in sorted(report.agreement.items())
                },
            }
        )
        if report.ok and a.freeze:
            freeze_dataset(s, ds.id)
            print(f"dataset {ds.id} frozen", file=sys.stderr)
        return 0 if report.ok else 1


def software_versions() -> dict[str, Any]:
    return {
        "python": platform.python_version(),
        "numpy": numpy.__version__,
        "normalization_version": NORMALIZATION_VERSION,
    }


def cmd_freeze(sf: sessionmaker[Session], a: argparse.Namespace) -> int:
    try:
        spec = json.loads(Path(a.config).read_text("utf-8"))
        name, model_id = spec["name"], spec["model_id"]
        provider = spec["provider"]
    except (OSError, ValueError, KeyError) as exc:
        raise CliError(f"invalid config file: {exc!r}", 2) from exc
    version = spec.get("prompt_version", "v1")
    with sf.begin() as s:
        existing = s.scalar(
            select(ExperimentConfig).where(
                ExperimentConfig.name == name,
                ExperimentConfig.prompt_version == version,
                ExperimentConfig.model_id == model_id,
            )
        )
        if existing is None:
            cap = spec.get("budget_cap_usd")
            existing = svc.create_config(
                s,
                name=name,
                prompt_version=version,
                provider=provider,
                model_id=model_id,
                prompt_template_text=spec.get("prompt_template_text") or build_template(),
                output_schema=spec.get("output_schema") or build_output_schema(),
                params={**DEFAULT_PARAMS, **spec.get("params", {})},
                is_hosted=bool(spec.get("is_hosted", False)),
                hosted_opt_in=bool(spec.get("hosted_opt_in", False)),
                model_version=spec.get("model_version"),
                model_digest=spec.get("model_digest"),
                budget_cap_usd=Decimal(str(cap)) if cap is not None else None,
                repetitions=int(spec.get("repetitions", 3)),
                bootstrap_resamples=int(spec.get("bootstrap_resamples", 2000)),
            )
        if existing.frozen_at is None:
            dataset_id = resolve_dataset(s, spec["dataset"]).id if spec.get("dataset") else None
            freeze_config(
                s,
                existing.id,
                FreezeInputs(
                    normalization_sha256=normalization_sha256(),
                    scoring_sha256=scoring_sha256(),
                    normalization_version=NORMALIZATION_VERSION,
                    dataset_id=dataset_id,
                    software_versions=software_versions(),
                    frozen_by=spec.get("frozen_by", "researcher"),
                ),
            )
        _emit({"config_id": str(existing.id), "freeze_sha256": existing.freeze_sha256})
    return 0


def _estimate(
    sf: sessionmaker[Session], config: ExperimentConfig, dataset_id: Any, settings: Settings
) -> dict[str, Any]:
    with sf() as s:
        refs = load_variant_refs(s, dataset_id)
        texts = dict(
            s.execute(
                select(SampleVariant.id, SampleVariant.text).where(
                    SampleVariant.id.in_([r.variant_id for r in refs])
                )
            ).all()
        )
    plan = build_call_plan(refs, config.repetitions, config.call_order_seed)
    in_tokens = 0.0
    per_type: dict[str, int] = {}
    for call in plan:
        r = render_prompt(
            config.prompt_template_text,
            config.output_schema,
            call.variant.doc_type,
            texts[call.variant.variant_id],
        )
        in_tokens += (len(r.system) + len(r.user) + len(json.dumps(r.json_schema))) / 3
        per_type[call.variant.doc_type] = per_type.get(call.variant.doc_type, 0) + 1
    max_out = int((config.params or {}).get("max_output_tokens", 2048))
    out_tokens = float(max_out * len(plan))  # upper bound: every call fills the output cap
    price = settings.llm_prices.get(config.model_id)
    cost: str
    if price is None:
        cost = "price not configured"
    else:
        usd = (
            Decimal(str(in_tokens)) * price.input_per_1m
            + Decimal(str(out_tokens)) * price.output_per_1m
        ) / Decimal(1_000_000)
        cost = f"{usd:.4f} USD (estimate)"
    return {
        "dry_run": True,
        "planned_calls": len(plan),
        "calls_by_doc_type": per_type,
        "repetitions": config.repetitions,
        "est_input_tokens": round(in_tokens),
        "est_output_tokens_upper_bound": round(out_tokens),
        "heuristic": "tokens = chars/3; output = max_output_tokens per call",
        "est_cost": cost,
    }


def cmd_run(
    sf: sessionmaker[Session], a: argparse.Namespace, override: ProviderOverride | None
) -> int:
    settings = get_settings()
    config_id = _uuid(a.config_id, "config_id")
    with sf() as s:
        config = s.get(ExperimentConfig, config_id)
        if config is None:
            raise NotFoundError("config not found")
        if a.dataset:
            dataset_id: Any = resolve_dataset(s, a.dataset).id
        else:
            bound = (config.freeze_manifest or {}).get("dataset")
            if not bound:
                raise CliError("--dataset is required (config is not bound to a dataset)", 2)
            dataset_id = uuid.UUID(bound["dataset_id"])
        s.expunge_all()
    if a.dry_run:
        _emit(_estimate(sf, config, dataset_id, settings))
        return 0
    ledger = DbLedgerWriter(sf)
    if override is not None:
        provider = override(config)
        for_seed = None
    else:
        provider, for_seed = build_providers(
            config, a.provider, settings, ledger, confirmed_hosted=a.i_confirm_hosted
        )
    if a.resume:
        run_id = _uuid(a.resume, "run id")
    else:
        with sf.begin() as s:
            run_id = svc.create_run(s, config_id, dataset_id, a.kind).id
    summary = execute_run(
        sf,
        run_id,
        provider=provider,
        ledger=ledger,
        provider_for_seed=for_seed,
        output_validator=validate_output,
        max_calls=a.max_calls,
        settings=RunnerSettings(backoff_base_s=a.backoff_s),
    )
    _emit({"run_id": str(run_id), **vars(summary)})
    return 0


def cmd_status(sf: sessionmaker[Session], a: argparse.Namespace) -> int:
    with sf() as s:
        _emit(svc.run_progress(s, _uuid(a.run_id, "run_id")))
    return 0


def cmd_score(sf: sessionmaker[Session], a: argparse.Namespace) -> int:
    summary = score_run(sf, _uuid(a.run_id, "run_id"))
    _emit(vars(summary))
    return 0


def cmd_analyze(sf: sessionmaker[Session], a: argparse.Namespace, *, persist: bool) -> int:
    out = run_analysis(
        sf,
        _uuid(a.run_id, "run_id"),
        out_dir=Path(a.out_dir) if a.out_dir else None,
        persist=persist,
        bootstrap_resamples=getattr(a, "bootstrap_resamples", None),
    )
    _emit(
        {
            "out_dir": str(out.out_dir),
            "analysis_run_ids": [str(i) for i in out.analysis_run_ids],
            "row_counts": out.manifest["row_counts"],
            "warnings": list(out.warnings),
        }
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="qurylys-research", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("import-dataset").add_argument("directory")
    v = sub.add_parser("validate")
    v.add_argument("dataset")
    v.add_argument("--freeze", action="store_true", help="freeze the dataset if valid")
    sub.add_parser("freeze").add_argument("config", help="config JSON file")
    r = sub.add_parser("run")
    r.add_argument("config_id")
    r.add_argument("--kind", choices=("pilot", "final"), required=True)
    r.add_argument("--provider", choices=tuple(PROVIDER_FOR_KIND), required=True)
    r.add_argument("--dataset", help="uuid | name[:version]; default: dataset bound at freeze")
    r.add_argument("--dry-run", action="store_true", help="print call plan + cost estimate only")
    r.add_argument("--i-confirm-hosted", action="store_true")
    r.add_argument("--max-calls", type=int)
    r.add_argument("--backoff-s", type=float, default=1.0, help="infra retry backoff base")
    r.add_argument("--resume", help="resume an existing run id instead of creating one")
    for name in ("status", "score"):
        sub.add_parser(name).add_argument("run_id")
    for name in ("analyze", "export"):
        sp = sub.add_parser(name)
        sp.add_argument("run_id")
        sp.add_argument("--out-dir", help="default: var/research_exports/<run_id>")
    return p


def main(
    argv: Sequence[str] | None = None,
    *,
    session_factory: sessionmaker[Session] | None = None,
    provider_override: ProviderOverride | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    if session_factory is None:
        from qurylys.db.session import SessionLocal

        session_factory = SessionLocal
    sf = session_factory
    register_default_provider_factory(sf)
    try:
        match args.command:
            case "import-dataset":
                return cmd_import(sf, args)
            case "validate":
                return cmd_validate(sf, args)
            case "freeze":
                return cmd_freeze(sf, args)
            case "run":
                return cmd_run(sf, args, provider_override)
            case "status":
                return cmd_status(sf, args)
            case "score":
                return cmd_score(sf, args)
            case "analyze":
                return cmd_analyze(sf, args, persist=True)
            case "export":
                return cmd_analyze(sf, args, persist=False)
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except ResearchError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    return 2


def register_default_provider_factory(sf: sessionmaker[Session]) -> None:
    """Celery path: build the provider for a config (hosted = guarded; the config's own
    hosted_opt_in is the explicit confirmation, the runner re-checks the dataset permission)."""
    reverse = {v: k for k, v in PROVIDER_FOR_KIND.items()}

    def factory(config_id: uuid.UUID) -> LlmProvider:
        with sf() as s:
            config = s.get(ExperimentConfig, config_id)
            if config is None:
                raise NotFoundError("config not found")
            s.expunge_all()
        provider, _ = build_providers(
            config,
            reverse[config.provider],
            get_settings(),
            DbLedgerWriter(sf),
            confirmed_hosted=config.hosted_opt_in,
        )
        return provider

    register_provider_factory(factory)


if __name__ == "__main__":
    sys.exit(main())
