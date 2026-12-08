"""`qurylys-research`: operator CLI for the Path A research pipeline.

    import-dataset <dir> | validate <dataset> [--profile P] [--freeze] | freeze <config.json>
    run <config_id> --kind pilot|final --provider mock|ollama|hosted [--dataset D] [--dry-run]
    status <run_id> | score <run_id> | analyze <run_id> | export <run_id>
    protocol list | protocol show <profile_id>

Protocol profile (research.protocol): `thesis_v1` (submitted A7 protocol) or
`product_default` (current behaviour, the default). Select it with `--profile` on `validate`
and with "protocol_profile" in the config JSON given to `freeze` (REQUIRED when the config is
bound to a final dataset; it is also stored on the draft as params.protocol_profile); the
freeze manifest records the profile id and content hash, and runs/analyses of that config
follow it.

Exit codes: 0 ok, 1 domain refusal / invalid dataset, 2 usage or safety refusal.
"""

import argparse
import csv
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

import qurylys.db.models  # noqa: F401  (full metadata before any mapper is used)
from qurylys.core.config import Settings, get_settings
from qurylys.db.research_models import (
    ExperimentConfig,
    ResearchDataset,
    SampleVariant,
)
from qurylys.evaluation.aggregate import ANALYSIS_VERSION
from qurylys.evaluation.normalize import NORMALIZATION_VERSION
from qurylys.evaluation.scoring import SCORING_VERSION
from qurylys.inference.base import ModelConfig
from qurylys.inference.token_estimate import estimate_call_tokens
from qurylys.research import experiments as svc
from qurylys.research.analysis import run_analysis
from qurylys.research.coverage import format_coverage_table
from qurylys.research.dataset import (
    FieldAgreement,
    dataset_coverage,
    freeze_dataset,
    import_dataset,
    load_variant_refs,
    validate_dataset,
)
from qurylys.research.errors import NotFoundError, ResearchError
from qurylys.research.freeze import FreezeInputs, freeze_config
from qurylys.research.invocation import DEFAULT_RETRY, invocation_config
from qurylys.research.ledger import DbLedgerWriter
from qurylys.research.plan import build_call_plan, render_prompt
from qurylys.research.prompts import build_output_schema, build_template, validate_output
from qurylys.research.protocol import (
    DEFAULT_PROFILE_ID,
    PROFILES,
    THESIS_ERROR_LABELS,
    UnknownProfileError,
    get_profile,
    profile_for_config,
    run_problems,
    unadjusted_ci_decision,
)
from qurylys.research.providers import (
    PROVIDER_FOR_KIND,
    ProviderFactory,
    ProviderRefusedError,
    build_provider_factory,
)
from qurylys.research.runner import execute_run
from qurylys.research.scoring_stage import score_run

DEFAULT_PARAMS: dict[str, Any] = {
    "temperature": 0.0,
    "top_p": 1.0,
    "max_output_tokens": 2048,
    "retry": dict(DEFAULT_RETRY),
}

ProviderOverride = Callable[[ExperimentConfig], ProviderFactory]
"""Test hook: config -> provider factory (ModelConfig -> provider)."""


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


def model_config_for(config: ExperimentConfig, seed: int | None = None) -> ModelConfig:
    """Effective invocation settings (frozen params + seed); see research.invocation."""
    return invocation_config(config, seed)


# --- commands -----------------------------------------------------------------------------


def cmd_import(sf: sessionmaker[Session], a: argparse.Namespace) -> int:
    with sf.begin() as s:
        ds = import_dataset(s, Path(a.directory))
        _emit({"dataset_id": str(ds.id), "name": ds.name, "version": ds.version, "kind": ds.kind})
    return 0


def _agreement_table(agreement: dict[str, FieldAgreement]) -> str:
    """Plain-text annotator A-vs-B agreement report (RD 7), one row per field."""
    lines = [
        "agreement (A vs B)",
        f"{'field':<22} {'n':>4} {'agreed':>6} {'percent':>8} {'kappa':>7}",
    ]
    for name, st in sorted(agreement.items()):
        kappa = "-" if st.kappa is None else f"{st.kappa:.3f}"
        lines.append(f"{name:<22} {st.n:>4} {st.agreed:>6} {st.percent:>8.3f} {kappa:>7}")
    return "\n".join(lines) + "\n"


def cmd_validate(sf: sessionmaker[Session], a: argparse.Namespace) -> int:
    profile = _profile(a.profile)
    with sf.begin() as s:
        ds = resolve_dataset(s, a.dataset)
        report = validate_dataset(s, ds.id, profile=profile)
        coverage = dataset_coverage(s, ds.id)
        _emit(
            {
                "dataset_id": str(ds.id),
                "protocol_profile": {"id": profile.id, "sha256": profile.sha256},
                "ok": report.ok,
                "counts": report.counts,
                "issues": [
                    {"code": i.code, "message": i.message, "sample": i.sample_ref}
                    for i in report.issues
                ],
                "warnings": [
                    {"code": i.code, "message": i.message, "sample": i.sample_ref}
                    for i in report.warnings
                ],
                "coverage": coverage,
                "agreement": {
                    k: {"n": v.n, "agreed": v.agreed, "percent": v.percent, "kappa": v.kappa}
                    for k, v in sorted(report.agreement.items())
                },
            }
        )
        print(format_coverage_table(coverage), file=sys.stderr)
        print(_agreement_table(report.agreement), file=sys.stderr)
        if report.ok and a.freeze:
            freeze_dataset(s, ds.id, profile=profile)
            print(f"dataset {ds.id} frozen", file=sys.stderr)
        return 0 if report.ok else 1


def _profile(profile_id: str | None) -> Any:
    try:
        return get_profile(profile_id)
    except UnknownProfileError as exc:
        raise CliError(str(exc), 2) from exc


def software_versions() -> dict[str, Any]:
    return {
        "python": platform.python_version(),
        "numpy": numpy.__version__,
        "normalization_version": NORMALIZATION_VERSION,
        "scoring_version": SCORING_VERSION,
        "analysis_version": ANALYSIS_VERSION,
    }


def cmd_freeze(sf: sessionmaker[Session], a: argparse.Namespace) -> int:
    try:
        spec = json.loads(Path(a.config).read_text("utf-8"))
        name, model_id = spec["name"], spec["model_id"]
        provider = spec["provider"]
    except (OSError, ValueError, KeyError) as exc:
        raise CliError(f"invalid config file: {exc!r}", 2) from exc
    version = spec.get("prompt_version", "v1")
    # Not stated = None: the freeze then uses the draft's profile, else product_default, and
    # refuses a config bound to a final dataset (protocol_profile_required_for_final).
    stated = spec.get("protocol_profile")
    profile_id = _profile(stated).id if stated is not None else None
    # Lineage (audit 6a-12): a final config names the pilot config it was derived from, so
    # pilot-level checks (e.g. output-mode fallback) follow the chain.
    derived = spec.get("derived_from")
    derived_from_id = _uuid(str(derived), "derived_from") if derived is not None else None
    with sf.begin() as s:
        bound_ds = resolve_dataset(s, spec["dataset"]) if spec.get("dataset") else None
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
                protocol_profile=profile_id,
                # gap #4: the bound dataset's glossary is part of the frozen config
                glossary_id=bound_ds.glossary_id if bound_ds is not None else None,
                derived_from_id=derived_from_id,
            )
        elif derived_from_id is not None and existing.derived_from_id != derived_from_id:
            raise CliError(
                f"config {existing.id} already exists with derived_from "
                f"{existing.derived_from_id}; give the derived config a new name",
                2,
            )
        if existing.frozen_at is None:
            freeze_config(
                s,
                existing.id,
                FreezeInputs(
                    dataset_id=bound_ds.id if bound_ds is not None else None,
                    software_versions=software_versions(),
                    frozen_by=spec.get("frozen_by", "researcher"),
                    protocol_profile=profile_id,
                ),
            )
        recorded = (existing.freeze_manifest or {}).get("protocol") or {}
        _emit(
            {
                "config_id": str(existing.id),
                "freeze_sha256": existing.freeze_sha256,
                "protocol_profile": {"id": recorded.get("id"), "sha256": recorded.get("sha256")},
            }
        )
    return 0


def _estimate(
    sf: sessionmaker[Session],
    config: ExperimentConfig,
    dataset_id: Any,
    settings: Settings,
    kind: str = "final",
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
        in_tokens += estimate_call_tokens(
            r.system, r.user, json.dumps(r.json_schema, ensure_ascii=False), 0
        )[0]
        per_type[call.variant.doc_type] = per_type.get(call.variant.doc_type, 0) + 1
    max_out = int((config.params or {}).get("max_output_tokens", 2048))
    out_tokens = float(max_out * len(plan))  # upper bound: every call fills the output cap
    try:
        profile = profile_for_config(config)
    except UnknownProfileError as exc:
        raise CliError(str(exc), 1) from exc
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
        "protocol_profile": profile.id,
        "protocol_problems": run_problems(profile, kind, len(plan)),
        "planned_calls": len(plan),
        "calls_by_doc_type": per_type,
        "repetitions": config.repetitions,
        "est_input_tokens": round(in_tokens),
        "est_output_tokens_upper_bound": round(out_tokens),
        "heuristic": (
            "input = inference.token_estimate.estimate_call_tokens (script-aware, conservative: "
            "Cyrillic/digits 1.5 chars/token, Latin 4, +64 overhead); "
            "output = max_output_tokens per call"
        ),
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
        dataset_kind = s.scalar(
            select(ResearchDataset.kind).where(ResearchDataset.id == dataset_id)
        )
        s.expunge_all()
    if a.dry_run:
        _emit(_estimate(sf, config, dataset_id, settings, a.kind))
        return 0
    ledger = DbLedgerWriter(sf)
    if override is not None:
        factory = override(config)
    else:
        try:
            factory = build_provider_factory(
                config,
                a.provider,
                settings,
                ledger,
                confirmed_hosted=a.i_confirm_hosted,
                dataset_kind=dataset_kind,
            )
        except ProviderRefusedError as exc:
            raise CliError(exc.message, 2) from exc
    if a.resume:
        run_id = _uuid(a.resume, "run id")
    else:
        with sf.begin() as s:
            run_id = svc.create_run(s, config_id, dataset_id, a.kind).id
    summary = execute_run(
        sf,
        run_id,
        provider_factory=factory,
        ledger=ledger,
        output_validator=validate_output,
        max_calls=a.max_calls,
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
        pilot=a.pilot,
    )
    # the profile run_analysis actually used (incl. a warned pilot fallback)
    extra = write_protocol_exports(Path(out.out_dir), out.profile_id, pilot=out.is_pilot)
    _emit(
        {
            "is_pilot": out.is_pilot,
            "protocol_profile": out.profile_id,
            "protocol_exports": extra,
            "out_dir": str(out.out_dir),
            "analysis_run_ids": [str(i) for i in out.analysis_run_ids],
            "row_counts": out.manifest["row_counts"],
            "warnings": list(out.warnings),
        }
    )
    return 0


ERROR_LABELS_CSV = "error_categories_labelled.csv"
THESIS_CONTRASTS_CSV = "contrasts_thesis_v1.csv"


def write_protocol_exports(out_dir: Path, profile_id: str, *, pilot: bool) -> list[str]:
    """Auxiliary CSVs next to the ANALYSIS_PLAN exports (they are derived from them and are not
    listed in manifest.json):

    - error_categories_labelled.csv: error_categories.csv + ``error_label`` (thesis taxonomy
      display name; stored codes are unchanged).
    - contrasts_thesis_v1.csv (thesis_v1 only): contrasts.csv with ``decision_thesis`` from the
      UNADJUSTED 95 % percentile CI for primary rows and ``p_holm`` renamed
      ``p_holm_exploratory`` (Holm is an exploratory secondary output under thesis_v1)."""
    written: list[str] = []
    src = out_dir / "error_categories.csv"
    if src.is_file():
        with src.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
            fields = [*(rows[0].keys() if rows else []), "error_label"]
        with (out_dir / ERROR_LABELS_CSV).open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
            w.writeheader()
            for r in rows:
                w.writerow({**r, "error_label": THESIS_ERROR_LABELS[r["error_category"]]})
        written.append(ERROR_LABELS_CSV)
    src = out_dir / "contrasts.csv"
    if PROFILES[profile_id].primary_decision == "unadjusted_ci" and src.is_file():
        with src.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        fields = [
            "p_holm_exploratory" if f == "p_holm" else f
            for f in (rows[0].keys() if rows else ["p_holm"])
        ] + ["decision_thesis"]

        def num(v: str) -> float | None:
            return float(v) if v not in ("", None) else None

        with (out_dir / THESIS_CONTRASTS_CSV).open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
            w.writeheader()
            for r in rows:
                out = {("p_holm_exploratory" if k == "p_holm" else k): v for k, v in r.items()}
                if r.get("family") != "primary":
                    out["decision_thesis"] = ""
                elif pilot:
                    out["decision_thesis"] = "pilot_not_confirmatory"
                else:
                    out["decision_thesis"] = unadjusted_ci_decision(
                        r["contrast_id"],
                        num(r["estimate_pp"]),
                        num(r["ci_low_pp"]),
                        num(r["ci_high_pp"]),
                    )
                w.writerow(out)
        written.append(THESIS_CONTRASTS_CSV)
    return written


def cmd_protocol(a: argparse.Namespace) -> int:
    if a.action == "list":
        _emit(
            [
                {"id": p.id, "version": p.version, "status": p.status, "sha256": p.sha256}
                for p in PROFILES.values()
            ]
        )
        return 0
    if not a.profile_id:
        raise CliError("protocol show needs a profile id", 2)
    _emit(_profile(a.profile_id).manifest_block())
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="qurylys-research", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("import-dataset").add_argument("directory")
    v = sub.add_parser("validate")
    v.add_argument("dataset")
    v.add_argument("--freeze", action="store_true", help="freeze the dataset if valid")
    v.add_argument(
        "--profile",
        choices=tuple(PROFILES),
        default=DEFAULT_PROFILE_ID,
        help="protocol profile to validate against (default: product_default)",
    )
    sub.add_parser("freeze").add_argument("config", help="config JSON file")
    r = sub.add_parser("run")
    r.add_argument("config_id")
    r.add_argument("--kind", choices=("pilot", "final"), required=True)
    r.add_argument("--provider", choices=tuple(PROVIDER_FOR_KIND), required=True)
    r.add_argument("--dataset", help="uuid | name[:version]; default: dataset bound at freeze")
    r.add_argument("--dry-run", action="store_true", help="print call plan + cost estimate only")
    r.add_argument("--i-confirm-hosted", action="store_true")
    r.add_argument("--max-calls", type=int)
    r.add_argument("--resume", help="resume an existing run id instead of creating one")
    pr = sub.add_parser("protocol", help="list / show research protocol profiles")
    pr.add_argument("action", choices=("list", "show"))
    pr.add_argument("profile_id", nargs="?")
    for name in ("status", "score"):
        sub.add_parser(name).add_argument("run_id")
    for name in ("analyze", "export"):
        sp = sub.add_parser(name)
        sp.add_argument("run_id")
        sp.add_argument("--out-dir", help="default: var/research_exports/<run_id>")
        sp.add_argument(
            "--pilot",
            action="store_true",
            help="analyse a pilot run (outputs labelled PILOT, no confirmatory decisions)",
        )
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
            case "protocol":
                return cmd_protocol(args)
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except ResearchError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
