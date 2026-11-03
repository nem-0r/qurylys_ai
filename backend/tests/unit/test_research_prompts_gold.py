"""Prompt template/schema v1, gold resolution, kappa and call-input mapping (pure, no DB)."""

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from qurylys.db.research_models import GoldLabel
from qurylys.evaluation.models import BOQ_ALL_FIELDS, CONTRACT_FIELDS
from qurylys.evaluation.scoring import parse_output
from qurylys.research.gold import cohen_kappa, resolve_labels
from qurylys.research.hashing import sha256_json
from qurylys.research.plan import PLACEHOLDER, render_prompt, validate_template
from qurylys.research.prompts import (
    build_output_schema,
    build_template,
    prompt_manifest,
    validate_output,
)
from qurylys.research.scoring_stage import call_input

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def label(
    role: str, value: str | None, *, flag: str = "value", n: int = 0, **kw: object
) -> GoldLabel:
    return GoldLabel(
        id=uuid.uuid4(),
        sample_id=uuid.UUID(int=1),
        sample_variant_id=None,
        field_name=str(kw.pop("field_name", "currency")),
        line_key="",
        annotator=role,
        role=role,
        canonical_value=value,
        flag=flag,
        created_at=T0 + timedelta(seconds=n),
        **kw,
    )


def test_template_is_valid_and_document_text_only_in_user() -> None:
    template = build_template()
    assert validate_template(template) == []
    assert set(template) == {"contract", "boq"}
    for part in template.values():
        assert part["user"].count(PLACEHOLDER) == 1
        assert PLACEHOLDER not in part["system"]
        assert "untrusted" in part["system"] and "null" in part["system"]
        assert "JSON" in part["system"]


def test_schema_matches_scorer_vocabulary() -> None:
    schema = build_output_schema()
    assert tuple(schema["contract"]["properties"]) == CONTRACT_FIELDS
    boq_line = schema["boq"]["$defs"]["BoqLine"]["properties"]
    assert tuple(boq_line) == BOQ_ALL_FIELDS
    assert schema["boq"]["required"] == ["lines"]


def test_template_and_schema_are_deterministic_and_hashed() -> None:
    assert build_template() == build_template()
    m = prompt_manifest()
    assert m["template_sha256"] == sha256_json(build_template())
    assert m["schema_sha256"] == sha256_json(build_output_schema())


def test_rendered_prompt_differs_only_in_document_text() -> None:
    t, s = build_template(), build_output_schema()
    a = render_prompt(t, s, "contract", "text RU")
    b = render_prompt(t, s, "contract", "text KZ")
    assert a.system == b.system and a.user != b.user


def test_validate_output_and_parse_output_agree() -> None:
    assert validate_output("contract", {"contract_number": None}) is None
    assert validate_output("boq", {"lines": [{"item_code": "1"}]}) is None
    for bad in ({}, {"lines": "x"}, {"lines": [1]}):
        assert validate_output("boq", bad)
        assert parse_output("boq", json.dumps(bad)).failure == "invalid_json"
    ok = parse_output("boq", json.dumps({"lines": [{"item_code": "1"}]}))
    assert ok.boq_lines is not None


def test_call_input_maps_outcomes() -> None:
    assert call_input("contract", "infra_failure", None).failure == "infra"
    assert call_input("contract", "invalid_json", "x").failure == "invalid_json"
    assert call_input("contract", "schema_error", "{}").failure == "invalid_json"
    assert call_input("contract", "ok", '{"currency": "KZT"}').contract == {"currency": "KZT"}


def test_gold_agreed_adjudicated_and_unresolved() -> None:
    units, problems = resolve_labels([label("A", "KZT"), label("B", "KZT")])
    assert problems == [] and next(iter(units.values())).status == "agreed"

    a, b = label("A", "KZT"), label("B", "USD")
    units, problems = resolve_labels([a, b])
    assert units == {} and "disagree" in problems[0]

    adj = label("adjudicator", "KZT", n=5, rationale="stated in clause 2")
    units, problems = resolve_labels([a, b, adj])
    unit = next(iter(units.values()))
    assert problems == [] and unit.status == "adjudicated" and unit.value.canonical == "KZT"

    units, problems = resolve_labels([label("A", "KZT")])
    assert units == {} and problems


def test_gold_not_present_ambiguous_and_accepted_forms() -> None:
    units, _ = resolve_labels(
        [label("A", None, flag="not_present"), label("B", None, flag="not_present")]
    )
    assert next(iter(units.values())).value.not_present
    units, _ = resolve_labels(
        [label("A", None, flag="ambiguous"), label("B", None, flag="ambiguous")]
    )
    unit = next(iter(units.values()))
    assert unit.status == "excluded" and unit.value.excluded
    units, _ = resolve_labels(
        [
            label("A", "x", field_name="customer", accepted_forms=["x", "y"]),
            label("B", "x", field_name="customer", accepted_forms=["z"]),
        ]
    )
    assert next(iter(units.values())).value.accepted == ("x", "y", "z")


def test_superseded_label_is_ignored() -> None:
    old = label("A", "KZT", n=0)
    new = label("A", "USD", n=1, supersedes_id=old.id)
    units, _ = resolve_labels([old, new, label("B", "USD", n=2)])
    assert next(iter(units.values())).value.canonical == "USD"


def test_cohen_kappa() -> None:
    assert cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == 1.0
    assert cohen_kappa(["a", "a"], ["a", "a"]) is None  # undefined: expected agreement 1
    assert cohen_kappa([], []) is None
    # po = 0.5, pe = 0.5 -> 0
    assert cohen_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == pytest.approx(0.0)
