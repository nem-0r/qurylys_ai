"""Wiring of protocol profiles into analysis, code hash, ledger, providers and the API."""

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from qurylys.api.v1.research import FreezeBody
from qurylys.core.config import get_settings
from qurylys.evaluation import codehash
from qurylys.evaluation.aggregate import AnalysisResult, ContrastRow
from qurylys.evaluation.export import write_csv
from qurylys.inference.base import CallPurpose, LedgerEntry, ModelConfig
from qurylys.inference.openai_compat import OpenAICompatResponse
from qurylys.research import providers
from qurylys.research.analysis import _fields_present, apply_primary_decision
from qurylys.research.ledger import DbLedgerWriter, ledger_row
from qurylys.research.protocol import PRODUCT_DEFAULT, THESIS_V1
from qurylys.research.runner import response_output_mode, response_provider_identity


def test_codehash_covers_protocol_modules() -> None:
    names = set(codehash.evaluation_code_files())
    assert {"qurylys/research/protocol.py", "qurylys/research/invariants.py"} <= names


def test_codehash_covers_modules_that_influence_results() -> None:
    names = set(codehash.evaluation_code_files())
    assert {
        "qurylys/research/dataset.py",  # invariant wiring / dataset validation
        "qurylys/research/freeze.py",  # freeze checklist, profile resolution
        "qurylys/research/providers.py",  # strict output mode
        "qurylys/research/cli.py",  # protocol exports
    } <= names


def _contrast(decision: str, est: float | None, lo: float | None, hi: float | None) -> ContrastRow:
    return ContrastRow(
        "ALL",
        "boq",
        "S1",
        "primary",
        "MACRO",
        est,
        lo,
        hi,
        2000,
        1,
        0.01,
        0.2,
        decision,
        15,
        5,
        5,
        5,
    )


def test_thesis_decision_uses_unadjusted_ci_and_keeps_pilot_rows() -> None:
    res = AnalysisResult(
        (),
        (),
        (
            _contrast("not_supported", -5.0, -9.0, -1.0),  # Holm said no, CI excludes 0
            _contrast("supported", 2.0, -1.0, 3.0),  # CI covers 0
            _contrast("pilot_only", -5.0, -9.0, -1.0),
            _contrast("", None, None, None),
        ),
    )
    out = apply_primary_decision(res, THESIS_V1).contrasts
    assert [r.decision for r in out] == [
        "supported",
        "not_supported",
        "pilot_only",
        "not_estimable",
    ]
    assert out[0].p_holm == 0.2  # Holm value is kept (exploratory column)
    assert apply_primary_decision(res, PRODUCT_DEFAULT) is res


def test_thesis_excl_infra_is_sensitivity_without_decision() -> None:
    excl = replace(_contrast("supported", -5.0, -9.0, -1.0), analysis_variant="EXCL_INFRA")
    sec = replace(excl, family="secondary", field_name="unit", decision="")
    res = AnalysisResult((), (), (excl, sec))
    out = apply_primary_decision(res, THESIS_V1).contrasts
    assert (out[0].family, out[0].decision) == ("sensitivity", "")
    assert out[0].estimate_pp == -5.0  # estimate and CI are still reported
    assert out[1] == sec  # non-primary rows untouched
    assert apply_primary_decision(res, PRODUCT_DEFAULT).contrasts[0].family == "primary"


def test_holm_column_renamed_only_on_request(tmp_path: Any) -> None:
    rows = [_contrast("supported", -5.0, -9.0, -1.0)]
    write_csv(tmp_path / "a.csv", "contrasts.csv", rows)
    write_csv(
        tmp_path / "b.csv",
        "contrasts.csv",
        rows,
        header_rename={"p_holm": "p_holm_exploratory"},
    )
    a = (tmp_path / "a.csv").read_text().splitlines()[0].split(",")
    b = (tmp_path / "b.csv").read_text().splitlines()[0].split(",")
    assert "p_holm" in a and "p_holm_exploratory" not in a
    assert "p_holm_exploratory" in b and "p_holm" not in b


def test_fields_present_follows_profile() -> None:
    row = SimpleNamespace(doc_type="contract", field_name="currency")
    row2 = SimpleNamespace(doc_type="contract", field_name="customer")
    fields, _ = _fields_present([row, row2], THESIS_V1)  # type: ignore[list-item]
    assert fields["contract"] == ("customer",)
    fields, _ = _fields_present([row, row2], PRODUCT_DEFAULT)  # type: ignore[list-item]
    assert fields["contract"] == ("customer", "currency") or set(fields["contract"]) == {
        "customer",
        "currency",
    }
    assert _fields_present([row2])[0] == _fields_present([row2], PRODUCT_DEFAULT)[0]


def _entry(**kw: Any) -> LedgerEntry:
    return LedgerEntry(
        purpose=CallPurpose.RESEARCH,
        config=ModelConfig(provider="mock", model_id="m"),
        is_hosted=False,
        outcome="ok",
        **kw,
    )


def test_ledger_row_stores_output_mode_inside_config_json() -> None:
    meta = {"requested_response_mode": "json_schema", "response_mode": "json_object"}
    assert ledger_row(_entry(output_mode=meta)).config["output_mode"] == meta
    assert "output_mode" not in ledger_row(_entry()).config


def test_response_output_mode_from_response() -> None:
    resp = OpenAICompatResponse(
        raw_text="{}",
        model_id="m",
        latency_ms=1,
        response_mode="json_schema",
        requested_response_mode="json_schema",
    )
    assert response_output_mode(resp) == {
        "requested_response_mode": "json_schema",
        "response_mode": "json_schema",
        "schema_fallback_used": False,
    }
    assert response_output_mode(SimpleNamespace()) is None


def test_provider_identity_is_stored_in_ledger_config() -> None:
    resp = OpenAICompatResponse(
        raw_text="{}",
        latency_ms=1,
        response_mode="json_schema",
        provider_request_id="req-9",
        provider_model="served-model-v3",
    )
    ident = response_provider_identity(resp)
    assert ident == {"request_id": "req-9", "model": "served-model-v3"}
    assert ledger_row(_entry(provider_response=ident)).config["provider_response"] == ident
    assert "provider_response" not in ledger_row(_entry()).config
    assert response_provider_identity(SimpleNamespace()) is None  # mock: nothing reported


TAMPERED = {"protocol": {**THESIS_V1.manifest_block(), "sha256": "0" * 64}}


def _factory_kw(
    monkeypatch: pytest.MonkeyPatch,
    manifest: Any,
    params: Any = None,
    dataset_kind: str | None = None,
) -> dict[str, Any]:
    seen: dict[str, Any] = {}

    def fake(cfg: ModelConfig, settings: Any, **kw: Any) -> Any:
        seen.update(kw)
        return object()

    monkeypatch.setattr(providers, "build_provider", fake)
    config = SimpleNamespace(
        provider="ollama", model_digest=None, freeze_manifest=manifest, params=params or {}
    )
    factory = providers.build_provider_factory(
        config,  # type: ignore[arg-type]
        "ollama",
        get_settings(),
        DbLedgerWriter(None),  # type: ignore[arg-type]
        confirmed_hosted=False,
        dataset_kind=dataset_kind,
    )
    factory(ModelConfig(provider="ollama", model_id="m"))
    return seen


@pytest.mark.parametrize(
    ("manifest", "params", "allow"),
    [
        (None, None, True),
        ({"protocol": THESIS_V1.manifest_block()}, None, False),
        # draft (pilot) config meant for thesis_v1: strict before any freeze
        (None, {"protocol_profile": "thesis_v1"}, False),
        (None, {"protocol_profile": "product_default"}, True),
    ],
)
def test_provider_strict_output_mode_only_for_thesis(
    monkeypatch: pytest.MonkeyPatch, manifest: Any, params: Any, allow: bool
) -> None:
    assert _factory_kw(monkeypatch, manifest, params)["allow_output_mode_fallback"] is allow


def test_provider_unusable_profile_falls_back_for_pilot_but_refuses_final(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("WARNING", logger="qurylys.research.providers"):
        kw = _factory_kw(monkeypatch, TAMPERED, dataset_kind="pilot")
    assert kw["allow_output_mode_fallback"] is True  # product_default
    assert "falling back to product_default" in caplog.text
    kw = _factory_kw(monkeypatch, None, {"protocol_profile": "gone_v9"}, dataset_kind=None)
    assert kw["allow_output_mode_fallback"] is True
    with pytest.raises(providers.ProviderRefusedError, match="protocol profile"):
        _factory_kw(monkeypatch, TAMPERED, dataset_kind="final")


def test_freeze_body_validates_profile() -> None:
    assert FreezeBody().protocol_profile is None
    assert FreezeBody(protocol_profile="thesis_v1").protocol_profile == "thesis_v1"
    with pytest.raises(ValidationError, match="unknown protocol profile"):
        FreezeBody(protocol_profile="nope")
