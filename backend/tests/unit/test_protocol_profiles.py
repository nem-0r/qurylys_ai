"""Protocol profiles (D1): thesis_v1 = submitted A7 protocol; product_default = unchanged.

Pure tests (no DB, no model). All data synthetic.
"""

import csv
import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

import qurylys.db.models  # noqa: F401  (full metadata before any mapper is used)
from qurylys.db.research_models import CONDITIONS, ExperimentConfig
from qurylys.db.research_models import GoldLabel as ResearchGoldLabel
from qurylys.evaluation.aggregate import ERROR_CATEGORIES
from qurylys.evaluation.models import BOQ_ALL_FIELDS, CONTRACT_FIELDS
from qurylys.evaluation.scoring import ErrorCategory
from qurylys.research import cli
from qurylys.research.dataset import DEFAULT_COUNTS
from qurylys.research.freeze import build_manifest, config_problems
from qurylys.research.gold import expected_units, gold_unit_issues
from qurylys.research.plan import VariantRef, build_call_plan
from qurylys.research.prompts import build_output_schema, build_template
from qurylys.research.protocol import (
    PRODUCT_DEFAULT,
    PROFILES,
    THESIS_ERROR_LABELS,
    THESIS_V1,
    ProtocolProfile,
    UnknownProfileError,
    get_profile,
    gold_structure_issues,
    profile_from_manifest,
    run_problems,
    scored_fields,
    thesis_error_label,
    unadjusted_ci_decision,
)
from qurylys.research.protocol import config_problems as profile_config_problems

THESIS_CONTRACT = (
    "contract_number",
    "contract_date",
    "customer",
    "contractor",
    "total_amount",
    "completion_deadline",
)
THESIS_BOQ = ("item_code", "description", "unit", "quantity", "unit_price", "line_total")


# --- registry and content -------------------------------------------------------------------


def test_registry_has_both_profiles_with_distinct_stable_hashes() -> None:
    assert set(PROFILES) == {"thesis_v1", "product_default"}
    assert THESIS_V1.sha256 != PRODUCT_DEFAULT.sha256
    assert THESIS_V1.sha256 == get_profile("thesis_v1").sha256 == THESIS_V1.sha256
    assert len(THESIS_V1.sha256) == 64
    block = THESIS_V1.manifest_block()
    assert block["id"] == "thesis_v1" and block["version"] == 1
    assert block["sha256"] == THESIS_V1.sha256
    assert ProtocolProfile.model_validate(block["content"]) == THESIS_V1


def test_thesis_v1_is_the_submitted_protocol() -> None:
    p = THESIS_V1
    assert p.conditions == tuple(CONDITIONS) and len(p.conditions) == 6
    assert p.counts["final"].contract == 15 and p.counts["final"].boq == 15
    assert p.counts["pilot"].total == 5
    assert p.repetitions == 3 and p.temperature == 0.0 and p.bootstrap_resamples == 2000
    assert p.contract_fields == THESIS_CONTRACT
    assert "currency" not in p.contract_fields
    assert p.exploratory_contract_fields == ("currency",)
    assert p.boq_fields == THESIS_BOQ
    assert p.boq_gold_lines_min == p.boq_gold_lines_max == 1
    assert p.primary_decision == "unadjusted_ci" and p.holm == "exploratory_secondary"
    assert p.primary_ci == "unadjusted_percentile_95"
    assert set(p.sensitivity_analyses) == {"EXCL_INFRA", "BOQ_WITHOUT_DESCRIPTION"}
    assert p.extra_experiments == ()
    assert p.planned_calls("final") == 540
    assert p.planned_calls("pilot") == 90
    assert p.invariants.numeric_tokens_identical == "error"
    assert p.invariants.glossary_final == "error" and p.invariants.glossary_other == "warn"


def test_product_default_matches_current_code_behaviour() -> None:
    p = PRODUCT_DEFAULT
    assert p.contract_fields == CONTRACT_FIELDS and "currency" in p.contract_fields
    assert len(p.contract_fields) == 7
    assert p.boq_fields == BOQ_ALL_FIELDS
    assert p.boq_gold_lines_min == 1 and p.boq_gold_lines_max is None
    assert p.boq_gold_lines_documented == (5, 10)  # documented, not enforced
    assert p.primary_decision == "holm" and p.holm == "primary"
    assert "E2_local_model" in p.extra_experiments
    assert {k: v.as_dict() for k, v in p.counts.items()} == DEFAULT_COUNTS
    assert p.planned_calls("final") is None  # repetitions not enforced
    assert {
        p.invariants.distinct_source_documents,
        p.invariants.numeric_tokens_identical,
        p.invariants.substitution_spans_only,
        p.invariants.glossary_final,
        p.invariants.glossary_other,
    } == {"warn"}
    assert scored_fields(None) == {"contract": CONTRACT_FIELDS, "boq": BOQ_ALL_FIELDS}
    assert scored_fields("thesis_v1") == {"contract": THESIS_CONTRACT, "boq": THESIS_BOQ}


def test_profiles_are_frozen_and_schema_validated() -> None:
    with pytest.raises(ValidationError):
        THESIS_V1.repetitions = 5  # type: ignore[misc]
    content = THESIS_V1.content()
    bad = [
        {**content, "contract_fields": ["contract_number", "bogus"]},
        {**content, "contract_fields": [*THESIS_CONTRACT, "currency"]},  # scored + exploratory
        {**content, "boq_gold_lines_min": 2, "boq_gold_lines_max": 1},
        {**content, "conditions": list(CONDITIONS)[:5]},
        {**content, "primary_decision": "holm"},  # holm primary decision but holm exploratory
        {**content, "unexpected": 1},
    ]
    for payload in bad:
        with pytest.raises(ValidationError):
            ProtocolProfile.model_validate(payload)


def test_unknown_profile_and_tampered_manifest_are_refused() -> None:
    with pytest.raises(UnknownProfileError):
        get_profile("thesis_v2")
    assert profile_from_manifest(None) is PRODUCT_DEFAULT
    assert profile_from_manifest({"path": "A"}) is PRODUCT_DEFAULT  # legacy manifest
    good = {"protocol": THESIS_V1.manifest_block()}
    assert profile_from_manifest(good) is THESIS_V1
    tampered = {"protocol": {**THESIS_V1.manifest_block(), "sha256": "0" * 64}}
    with pytest.raises(UnknownProfileError):
        profile_from_manifest(tampered)


# --- config / run conformance ---------------------------------------------------------------


def _config(**kw: object) -> ExperimentConfig:
    base: dict[str, object] = {
        "name": "E1",
        "path": "A",
        "provider": "mock",
        "model_id": "mock-1",
        "is_hosted": False,
        "hosted_opt_in": False,
        "params": {"temperature": 0.0, "top_p": 1.0, "max_output_tokens": 2048},
        "prompt_version": "v1",
        "prompt_template_text": build_template(),
        "output_schema": build_output_schema(),
        "call_order_seed": 1,
        "model_seed": 2,
        "bootstrap_seed": 3,
        "repetitions": 3,
        "bootstrap_resamples": 2000,
        "budget_cap_usd": Decimal("1.5"),
    }
    base.update(kw)
    return ExperimentConfig(**base)


def _profile_problems(profile: ProtocolProfile, cfg: ExperimentConfig) -> list[str]:
    return profile_config_problems(
        profile,
        path=cfg.path,
        repetitions=cfg.repetitions,
        bootstrap_resamples=cfg.bootstrap_resamples,
        params=cfg.params,
        output_schema=cfg.output_schema,
    )


def test_thesis_config_rules() -> None:
    assert _profile_problems(THESIS_V1, _config()) == []
    # the current schema still requests currency: allowed (requested, not scored)
    assert "currency" in json.dumps(build_output_schema()["contract"])
    bad = _config(
        params={"temperature": 0.2, "top_p": 1.0, "max_output_tokens": 2048},
        repetitions=2,
        bootstrap_resamples=1000,
    )
    problems = " | ".join(_profile_problems(THESIS_V1, bad))
    assert "temperature must be 0.0" in problems
    assert "repetitions must be 3" in problems
    assert "bootstrap_resamples must be 2000" in problems
    assert _profile_problems(PRODUCT_DEFAULT, bad) == []
    no_temp = _config(params={"top_p": 1.0})
    assert any("temperature" in p for p in _profile_problems(THESIS_V1, no_temp))
    schema = build_output_schema()
    del schema["contract"]["properties"]["completion_deadline"]
    assert any(
        "lacks scored fields ['completion_deadline']" in p
        for p in _profile_problems(THESIS_V1, _config(output_schema=schema))
    )
    # freeze.config_problems applies the profile on top of the existing checklist
    assert any("repetitions" in p for p in config_problems(bad, THESIS_V1))
    assert not any("repetitions" in p for p in config_problems(bad))


def _refs(n_contract: int, n_boq: int) -> list[VariantRef]:
    out = []
    for i in range(n_contract + n_boq):
        doc_type = "contract" if i < n_contract else "boq"
        out += [VariantRef(uuid.uuid4(), f"SYN-{i:02d}", doc_type, c) for c in CONDITIONS]
    return out


def test_thesis_final_plan_is_540_unique_calls() -> None:
    plan = build_call_plan(_refs(15, 15), THESIS_V1.repetitions or 0, order_seed=7)
    assert len(plan) == 540 and len({c.key for c in plan}) == 540
    assert run_problems(THESIS_V1, "final", len(plan)) == []
    short = build_call_plan(_refs(15, 14), 3, order_seed=7)
    assert run_problems(THESIS_V1, "final", len(short)) == [
        "thesis_v1: final run must plan 540 calls, plan has 522"
    ]
    pilot = build_call_plan(_refs(2, 3), 3, order_seed=7)
    assert run_problems(THESIS_V1, "pilot", len(pilot)) == []
    assert run_problems(PRODUCT_DEFAULT, "final", len(short)) == []


# --- gold structure ---------------------------------------------------------------------------


def test_thesis_rejects_boq_with_other_than_one_gold_line() -> None:
    assert gold_structure_issues(THESIS_V1, "boq", 1, THESIS_BOQ) == []
    codes = [c for c, _ in gold_structure_issues(THESIS_V1, "boq", 5, THESIS_BOQ)]
    assert codes == ["boq_gold_lines_count"]
    assert gold_structure_issues(PRODUCT_DEFAULT, "boq", 5, THESIS_BOQ) == []
    assert gold_structure_issues(PRODUCT_DEFAULT, "boq", 12, THESIS_BOQ) == []
    # zero lines is reported by the existing no_gold_lines rule, not twice
    assert gold_structure_issues(THESIS_V1, "boq", 0, ()) == []


def test_thesis_rejects_currency_as_scored_contract_gold() -> None:
    issues = gold_structure_issues(THESIS_V1, "contract", 0, [*THESIS_CONTRACT, "currency"])
    assert [c for c, _ in issues] == ["field_not_in_profile"]
    assert "exploratory" in issues[0][1]
    assert gold_structure_issues(THESIS_V1, "contract", 0, THESIS_CONTRACT) == []
    assert gold_structure_issues(PRODUCT_DEFAULT, "contract", 0, CONTRACT_FIELDS) == []
    # names outside the vocabulary are left to unknown_gold_unit (no double report)
    assert gold_structure_issues(PRODUCT_DEFAULT, "contract", 0, ["bogus"]) == []


T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _label(field: str, role: str, n: int, value: str = "v") -> ResearchGoldLabel:
    return ResearchGoldLabel(
        id=uuid.uuid4(),
        sample_id=uuid.uuid4(),
        sample_variant_id=None,
        supersedes_id=None,
        field_name=field,
        line_key="",
        annotator=role,
        role=role,
        raw_value=value,
        canonical_value=value,
        accepted_forms=None,
        flag="value",
        supporting_span=value,
        created_at=T0 + timedelta(seconds=n),
    )


def test_required_gold_matrix_is_profile_driven() -> None:
    assert expected_units("contract", []) == {(f, "") for f in CONTRACT_FIELDS}
    assert expected_units("contract", [], THESIS_CONTRACT) == {(f, "") for f in THESIS_CONTRACT}
    labels = [
        _label(f, r, i) for i, (f, r) in enumerate((f, r) for f in THESIS_CONTRACT for r in "AB")
    ]
    product = gold_unit_issues("contract", labels, [])
    assert ("missing_gold_unit", "no gold labels for currency") in product
    assert gold_unit_issues("contract", labels, [], required_fields=THESIS_CONTRACT) == []


# --- manifest -------------------------------------------------------------------------------


def _manifest(config: ExperimentConfig, **kw: object) -> dict[str, object]:
    args: dict[str, object] = {
        "normalization_sha256": "a" * 64,
        "normalization_version": "n1",
        "scoring_sha256": "b" * 64,
        "glossary_hash": None,
        "analysis_plan_sha256": "c" * 64,
        "dataset": {"content_hash": "d" * 64},
        "software_versions": {"python": "3.12"},
    }
    args.update(kw)
    return build_manifest(config, **args)  # type: ignore[arg-type]


def test_manifest_records_profile_and_glossary_only_when_given() -> None:
    legacy = _manifest(_config())
    assert "protocol" not in legacy and "glossary_full_sha256" not in legacy
    gid = uuid.uuid4()
    m = _manifest(
        _config(glossary_id=gid),
        glossary_hash="e" * 64,
        protocol=THESIS_V1.manifest_block(),
        glossary_full_hash="f" * 64,
    )
    assert m["protocol"]["id"] == "thesis_v1"  # type: ignore[index]
    assert m["protocol"]["sha256"] == THESIS_V1.sha256  # type: ignore[index]
    assert m["glossary_id"] == str(gid)
    assert m["glossary_sha256"] == "e" * 64 and m["glossary_full_sha256"] == "f" * 64
    other = _manifest(
        _config(glossary_id=gid),
        glossary_hash="e" * 64,
        protocol=PRODUCT_DEFAULT.manifest_block(),
        glossary_full_hash="f" * 64,
    )
    assert other != m


# --- error taxonomy and decisions -----------------------------------------------------------


def test_error_labels_cover_every_stored_code_without_renaming() -> None:
    assert set(THESIS_ERROR_LABELS) == {c.value for c in ErrorCategory} == set(ERROR_CATEGORIES)
    assert thesis_error_label("incorrect") == "wrong value"
    assert thesis_error_label("hallucinated") == "unsupported value"
    assert thesis_error_label("infra_failure") == "service failure"
    assert thesis_error_label("invalid_json") == "invalid JSON"
    assert thesis_error_label("wrong_field") == "wrong field"
    assert thesis_error_label("missing") == "missing"
    assert ErrorCategory.INCORRECT.value == "incorrect"  # stored value untouched
    with pytest.raises(ValueError):
        thesis_error_label("wrong value")


def test_unadjusted_ci_decision() -> None:
    assert unadjusted_ci_decision("S1", -5.0, -9.0, -1.0) == "supported"
    assert unadjusted_ci_decision("S2", 4.0, 1.0, 7.0) == "contradicted"
    assert unadjusted_ci_decision("S3", -2.0, -6.0, 0.0) == "not_supported"
    assert unadjusted_ci_decision("S1", None, None, None) == "not_estimable"


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def test_protocol_exports(tmp_path: Path) -> None:
    _write_csv(
        tmp_path / "error_categories.csv",
        ["doc_type", "condition", "field_name", "error_category", "count", "proportion",
         "denominator"],
        [["boq", "RU_S", "__all__", "hallucinated", "1", "0.5", "2"],
         ["boq", "RU_S", "__all__", "none", "1", "0.5", "2"]],
    )  # fmt: skip
    header = ["analysis_variant", "doc_type", "contrast_id", "family", "field_name",
              "estimate_pp", "ci_low_pp", "ci_high_pp", "B", "bootstrap_seed", "p_boot",
              "p_holm", "decision", "n_docs", "n_neg", "n_zero", "n_pos"]  # fmt: skip
    _write_csv(
        tmp_path / "contrasts.csv",
        header,
        [["ALL", "boq", "S1", "primary", "__macro__", "-4", "-8", "-1", "2000", "1", "0.01",
          "0.06", "not_supported", "15", "9", "3", "3"],
         ["ALL", "boq", "C2", "secondary", "__macro__", "1", "-2", "3", "2000", "1", "0.4",
          "", "", "15", "5", "5", "5"]],
    )  # fmt: skip
    written = cli.write_protocol_exports(tmp_path, "thesis_v1", pilot=False)
    assert written == [cli.ERROR_LABELS_CSV, cli.THESIS_CONTRASTS_CSV]
    with (tmp_path / cli.ERROR_LABELS_CSV).open(encoding="utf-8") as fh:
        labels = [r["error_label"] for r in csv.DictReader(fh)]
    assert labels == ["unsupported value", "correct"]
    with (tmp_path / cli.THESIS_CONTRASTS_CSV).open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert "p_holm" not in rows[0] and rows[0]["p_holm_exploratory"] == "0.06"
    # Holm says not_supported; the thesis primary decision uses the unadjusted CI
    assert rows[0]["decision"] == "not_supported" and rows[0]["decision_thesis"] == "supported"
    assert rows[1]["decision_thesis"] == ""
    pilot = cli.write_protocol_exports(tmp_path, "thesis_v1", pilot=True)
    assert cli.THESIS_CONTRASTS_CSV in pilot
    with (tmp_path / cli.THESIS_CONTRASTS_CSV).open(encoding="utf-8") as fh:
        assert next(csv.DictReader(fh))["decision_thesis"] == "pilot_not_confirmatory"
    (tmp_path / cli.THESIS_CONTRASTS_CSV).unlink()
    assert cli.write_protocol_exports(tmp_path, "product_default", pilot=False) == [
        cli.ERROR_LABELS_CSV
    ]
    assert not (tmp_path / cli.THESIS_CONTRASTS_CSV).exists()


# --- CLI ------------------------------------------------------------------------------------


def test_cli_protocol_commands_and_profile_flag(capsys: pytest.CaptureFixture[str]) -> None:
    sentinel = object()
    assert cli.main(["protocol", "list"], session_factory=sentinel) == 0  # type: ignore[arg-type]
    listed = json.loads(capsys.readouterr().out)
    assert {p["id"] for p in listed} == {"thesis_v1", "product_default"}
    assert cli.main(["protocol", "show", "thesis_v1"], session_factory=sentinel) == 0  # type: ignore[arg-type]
    shown = json.loads(capsys.readouterr().out)
    assert shown["sha256"] == THESIS_V1.sha256
    assert shown["content"]["contract_fields"] == list(THESIS_CONTRACT)
    args = cli.build_parser().parse_args(["validate", "ds", "--profile", "thesis_v1"])
    assert args.profile == "thesis_v1"
    assert cli.build_parser().parse_args(["validate", "ds"]).profile == "product_default"
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["validate", "ds", "--profile", "nope"])


# --- review fixes: product permissiveness, freeze profile, draft profile, fallback ----------


def test_product_default_freeze_does_not_require_the_full_field_set_in_schema() -> None:
    schema = build_output_schema()
    del schema["contract"]["properties"]["currency"]
    del schema["boq"]["$defs"]["BoqLine"]["properties"]["description"]
    assert _profile_problems(PRODUCT_DEFAULT, _config(output_schema=schema)) == []
    full = {"temperature": 0.0, "top_p": 1.0, "max_output_tokens": 2048, "retry": {}}
    assert config_problems(_config(output_schema=schema, params=full), PRODUCT_DEFAULT) == []
    assert config_problems(_config(output_schema=schema, params=full), THESIS_V1) != []
    # thesis_v1 still requires its six scored fields per doc type
    problems = _profile_problems(THESIS_V1, _config(output_schema=schema))
    assert problems == ["thesis_v1: output_schema[boq] lacks scored fields ['description']"]


def test_freeze_profile_is_required_for_a_final_dataset() -> None:
    from qurylys.research.protocol import (
        PROFILE_REQUIRED_FOR_FINAL,
        ProfileRequiredError,
        resolve_freeze_profile,
    )

    with pytest.raises(ProfileRequiredError, match=PROFILE_REQUIRED_FOR_FINAL):
        resolve_freeze_profile(None, None, "final")
    # pilot / synthetic / unbound keep the previous default
    for kind in ("pilot", "synthetic", None):
        assert resolve_freeze_profile(None, None, kind) is PRODUCT_DEFAULT
    assert resolve_freeze_profile("thesis_v1", None, "final") is THESIS_V1
    assert resolve_freeze_profile("product_default", None, "final") is PRODUCT_DEFAULT
    # the profile stated on the draft config is explicit too
    assert resolve_freeze_profile(None, "thesis_v1", "final") is THESIS_V1
    with pytest.raises(UnknownProfileError, match="created for 'thesis_v1'"):
        resolve_freeze_profile("product_default", "thesis_v1", "final")
    with pytest.raises(UnknownProfileError):
        resolve_freeze_profile("nope", None, "final")


def test_draft_config_profile_comes_from_params() -> None:
    from qurylys.research.invocation import invocation_config, params_problems
    from qurylys.research.protocol import draft_profile_id, profile_for_config

    params = {"temperature": 0.0, "top_p": 1.0, "max_output_tokens": 2048}
    draft = _config(params={**params, "protocol_profile": "thesis_v1"})
    assert draft_profile_id(draft) == "thesis_v1"
    assert profile_for_config(draft) is THESIS_V1
    assert profile_for_config(_config(params=params)) is PRODUCT_DEFAULT
    # the key is an accepted param, validated, and never reaches the model invocation
    assert params_problems(draft.params, frozen=False) == []
    assert "protocol_profile" not in invocation_config(draft, 1).model_dump(mode="json")["extra"]
    assert any(
        "params.protocol_profile must be one of" in p
        for p in params_problems({**params, "protocol_profile": "nope"}, frozen=False)
    )
    # a frozen config follows its manifest block, not the params
    frozen = _config(
        params={**params, "protocol_profile": "thesis_v1"},
        freeze_manifest={"protocol": THESIS_V1.manifest_block()},
    )
    assert profile_for_config(frozen) is THESIS_V1
    legacy = _config(params=params, freeze_manifest={"path": "A"})
    assert profile_for_config(legacy) is PRODUCT_DEFAULT


def test_unusable_profile_falls_back_except_for_final() -> None:
    from qurylys.research.protocol import profile_or_fallback

    block = THESIS_V1.manifest_block()
    tampered = _config(freeze_manifest={"protocol": {**block, "sha256": "0" * 64}})
    unknown_draft = _config(params={"temperature": 0.0, "protocol_profile": "gone_v9"})
    warned: list[str] = []
    for cfg in (tampered, unknown_draft):
        for kind in ("pilot", "synthetic", None):
            profile, note = profile_or_fallback(cfg, dataset_kind=kind, warn=warned.append)
            assert profile is PRODUCT_DEFAULT and note is not None
            assert "falling back to product_default" in note
        with pytest.raises(UnknownProfileError):
            profile_or_fallback(cfg, dataset_kind="final")
    assert len(warned) == 6
    assert profile_or_fallback(_config(), dataset_kind="final") == (PRODUCT_DEFAULT, None)
