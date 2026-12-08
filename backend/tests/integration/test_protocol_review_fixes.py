"""Protocol review fixes against real Postgres (synthetic data only, offline stub provider):
strict output-mode abort, strict substitution logs, explicit profile for final freezes, draft
profiles for pilots, the pilot output-mode fallback gate and the pilot analysis fallback."""

import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session, sessionmaker
from test_research_api import _problem, api  # noqa: F401  (fixture re-export)
from test_research_pipeline import (  # noqa: F401  (fixture re-export)
    NO_SLEEP,
    PARAMS,
    StubLlm,
    final_dataset,
    load_dataset,
    make_config,
    make_run,
    ok_response,
    sf,
)

from qurylys.db.research_models import (
    ExperimentConfig,
    ExperimentRun,
    FieldScore,
    LlmCallLedger,
    ModelCall,
    ResearchSample,
    SampleVariant,
)
from qurylys.inference.base import OutputModeFallbackRefusedError, StructuredRequest
from qurylys.inference.openai_compat import OpenAICompatResponse
from qurylys.research import experiments as svc
from qurylys.research.analysis import run_analysis
from qurylys.research.dataset import validate_dataset
from qurylys.research.errors import FreezeError, RunRefusedError
from qurylys.research.freeze import FreezeInputs, freeze_config
from qurylys.research.ledger import DbLedgerWriter
from qurylys.research.runner import execute_run
from qurylys.research.scoring_stage import score_run

pytestmark = pytest.mark.integration


# --- item 1: strict output-mode refusal aborts the run ------------------------------------


def test_output_mode_refusal_fails_the_run_and_is_never_scored(
    sf: sessionmaker[Session],  # noqa: F811
) -> None:
    ds = load_dataset(sf)
    cfg = make_config(sf)
    run = make_run(sf, cfg, ds)

    def refuse(_n: int, _req: StructuredRequest) -> Any:
        raise OutputModeFallbackRefusedError(
            "output_mode_fallback_refused: provider rejected json_schema (400)"
        )

    llm = StubLlm(refuse)
    res = execute_run(sf, run, provider_factory=llm, ledger=DbLedgerWriter(sf), settings=NO_SLEEP)
    assert res.status == "failed" and llm.n_calls == 1  # no retry, no further calls
    with sf() as s:
        saved = s.get(ExperimentRun, run)
        assert saved is not None
        assert (saved.failure_reason or "").startswith("output_mode_fallback_refused")
        statuses = dict(
            s.execute(
                select(ModelCall.status, func.count())
                .where(ModelCall.experiment_run_id == run)
                .group_by(ModelCall.status)
            ).all()
        )
        assert statuses == {"pending": 90}  # nothing terminal: nothing scored as invalid_json
        assert (
            s.scalar(select(func.sum(ModelCall.attempts)).where(ModelCall.experiment_run_id == run))
            == 1
        )  # fmt: skip  (the sent request stays counted)
        (row,) = s.scalars(select(LlmCallLedger).where(LlmCallLedger.experiment_run_id == run))
        assert row.outcome == "infra_failure" and row.failure_kind == "infra"
        assert (row.error or "").startswith("output_mode_fallback_refused")
        assert s.scalar(select(func.count()).select_from(FieldScore)) == 0


# --- items 2/3: strict substitution logs under thesis_v1 ------------------------------------


def test_missing_substitution_log_is_an_error_only_under_thesis(
    sf: sessionmaker[Session],  # noqa: F811
) -> None:
    ds = load_dataset(sf, freeze=False)
    with sf() as s:
        thesis = validate_dataset(s, ds, profile="thesis_v1")
        product = validate_dataset(s, ds, profile="product_default")
    absent_err = [i for i in thesis.issues if i.code == "substitution_log_absent"]
    assert absent_err and "no substitution_log" in absent_err[0].message
    assert not [i for i in thesis.warnings if i.code == "substitution_log_absent"]
    assert not [i for i in product.issues if i.code == "substitution_log_absent"]
    assert [i for i in product.warnings if i.code == "substitution_log_absent"]


def test_thesis_validates_substitution_log_against_the_glossary(
    sf: sessionmaker[Session],  # noqa: F811
) -> None:
    ds = load_dataset(sf, freeze=False)
    with sf.begin() as s:
        s.execute(text("SET LOCAL session_replication_role = replica"))
        var = s.scalars(
            select(SampleVariant)
            .join(ResearchSample, ResearchSample.id == SampleVariant.sample_id)
            .where(ResearchSample.dataset_id == ds, SampleVariant.condition == "RU_VARIANT")
            .order_by(ResearchSample.source_doc_ref)
        ).first()
        assert var is not None
        ref = s.get(ResearchSample, var.sample_id).source_doc_ref  # type: ignore[union-attr]
        # a log entry without standard_surface: malformed under thesis_v1
        s.execute(
            update(SampleVariant)
            .where(SampleVariant.id == var.id)
            .values(substitution_log=[{"variant_start": 0, "variant_end": 1}])
        )
    with sf() as s:
        thesis = validate_dataset(s, ds, profile="thesis_v1")
        product = validate_dataset(s, ds, profile="product_default")
    mine = [
        i for i in thesis.issues if i.sample_ref == ref and i.code == "substitution_outside_log"
    ]
    assert mine and "needs both standard_surface and variant_surface" in mine[0].message
    # product_default keeps the old, lenient check (warning only, no glossary requirement)
    assert not [i for i in product.issues if i.code == "substitution_outside_log"]


# --- item 5: explicit profile for a final freeze --------------------------------------------


def test_freeze_bound_to_final_needs_an_explicit_profile(
    sf: sessionmaker[Session],  # noqa: F811
    tmp_path: Path,
) -> None:
    final_ds = final_dataset(sf, tmp_path)
    cfg = make_config(sf, "P5")
    with pytest.raises(FreezeError) as exc, sf.begin() as s:
        freeze_config(s, cfg, FreezeInputs(dataset_id=final_ds))
    assert exc.value.message == "protocol_profile_required_for_final"
    # unbound (and therefore pilot/synthetic use) keeps the previous default
    unbound = make_config(sf, "P5-unbound")
    with sf.begin() as s:
        frozen = freeze_config(s, unbound, FreezeInputs())
        assert (frozen.freeze_manifest or {})["protocol"]["id"] == "product_default"
    # a profile stated on the draft counts as explicit
    drafted = make_config(sf, "P5-draft", protocol_profile="product_default")
    with sf.begin() as s:
        frozen = freeze_config(s, drafted, FreezeInputs(dataset_id=final_ds))
        assert (frozen.freeze_manifest or {})["protocol"]["id"] == "product_default"
        assert frozen.params["protocol_profile"] == "product_default"
    # ... and must agree with the freeze request
    clash = make_config(sf, "P5-clash", protocol_profile="product_default")
    with pytest.raises(FreezeError, match="created for 'product_default'"), sf.begin() as s:
        freeze_config(s, clash, FreezeInputs(dataset_id=final_ds, protocol_profile="thesis_v1"))


def test_api_freeze_bound_to_final_needs_an_explicit_profile(
    api: tuple[TestClient, list[uuid.UUID]],  # noqa: F811
    sf: sessionmaker[Session],  # noqa: F811
    tmp_path: Path,
) -> None:
    from test_research_api import BODY

    client, _ = api
    final_ds = final_dataset(sf, tmp_path)
    exp = client.post("/api/v1/research/experiments", json=BODY).json()
    url = f"/api/v1/research/experiments/{exp['id']}/freeze"
    p = _problem(client.post(url, json={"dataset_id": str(final_ds)}), 409, "freeze-refused")
    assert p["title"] == "protocol_profile_required_for_final"
    assert "explicit protocol profile" in p["details"][0]
    bad = client.post(
        "/api/v1/research/experiments", json={**BODY, "name": "x", "protocol_profile": "nope"}
    )
    assert bad.status_code == 422
    ok = client.post(
        "/api/v1/research/experiments",
        json={**BODY, "name": "api-thesis", "protocol_profile": "thesis_v1"},
    )
    assert ok.status_code == 201, ok.text


# --- item 6: draft profile for pilots; fallback pilots block the final ----------------------


def test_thesis_draft_pilot_gets_thesis_structural_checks(
    sf: sessionmaker[Session],  # noqa: F811
) -> None:
    ds = load_dataset(sf)
    product = make_config(sf, "P6-product")
    thesis = make_config(sf, "P6-thesis", protocol_profile="thesis_v1")
    with sf() as s:
        cfg = s.get(ExperimentConfig, thesis)
        assert cfg is not None and cfg.params["protocol_profile"] == "thesis_v1"
    make_run(sf, product, ds)  # product draft: unchanged behaviour
    # the synthetic pilot fixture is product-shaped (several BoQ gold lines, scored currency):
    # the thesis draft's pilot is refused by the thesis structural checks before any call
    with pytest.raises(RunRefusedError) as exc, sf.begin() as s:
        svc.create_run(s, thesis, ds, "pilot")
    assert exc.value.message == "dataset does not conform to protocol thesis_v1"
    codes = {d.split(":")[0] for d in exc.value.details}
    assert codes & {"boq_gold_lines_count", "field_not_in_profile"}, exc.value.details


def _fallback_response(_n: int, req: StructuredRequest) -> Any:
    base = ok_response(req=req)
    return OpenAICompatResponse(
        **base.model_dump(),
        response_mode="json_object",
        schema_fallback_used=True,
        requested_response_mode="json_schema",
    )


def test_final_run_refused_after_a_pilot_with_output_mode_fallback(
    sf: sessionmaker[Session],  # noqa: F811
    tmp_path: Path,
) -> None:
    pilot_ds = load_dataset(sf)
    final_ds = final_dataset(sf, tmp_path)
    cfg = make_config(sf, "P6-fallback")
    pilot = make_run(sf, cfg, pilot_ds)
    res = execute_run(
        sf,
        pilot,
        provider_factory=StubLlm(_fallback_response),
        ledger=DbLedgerWriter(sf),
        settings=NO_SLEEP,
    )
    assert res.status == "completed"
    with sf.begin() as s:
        freeze_config(s, cfg, FreezeInputs(dataset_id=final_ds, protocol_profile="product_default"))
    with pytest.raises(RunRefusedError) as exc, sf.begin() as s:
        svc.create_run(s, cfg, final_ds, "final")
    assert any("switched output mode" in d and str(pilot) in d for d in exc.value.details)


# --- item 10: pilot analysis falls back instead of a server error ---------------------------


def test_pilot_analysis_with_unusable_profile_falls_back_with_warning(
    sf: sessionmaker[Session],  # noqa: F811
    tmp_path: Path,
) -> None:
    ds = load_dataset(sf)
    cfg = make_config(sf, "P10")
    pilot = make_run(sf, cfg, ds)
    execute_run(sf, pilot, provider_factory=StubLlm(), ledger=DbLedgerWriter(sf), settings=NO_SLEEP)
    score_run(sf, pilot)
    with sf.begin() as s:  # simulate a profile that no longer exists (immutability bypassed)
        s.execute(text("SET LOCAL session_replication_role = replica"))
        s.execute(
            update(ExperimentConfig)
            .where(ExperimentConfig.id == cfg)
            .values(params={**PARAMS, "protocol_profile": "gone_v9"})
        )
    out = run_analysis(
        sf, pilot, out_dir=tmp_path / "a", persist=False, bootstrap_resamples=100, pilot=True
    )
    assert out.profile_id == "product_default"
    assert any("falling back to product_default" in w for w in out.warnings)
