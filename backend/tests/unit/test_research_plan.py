"""Call plan, seeds, prompt rendering and freeze-hash stability (pure, no DB)."""

import copy
import uuid
from decimal import Decimal
from itertools import groupby, pairwise

import pytest

from qurylys.db.research_models import CONDITIONS, ExperimentConfig
from qurylys.research.freeze import build_manifest
from qurylys.research.hashing import canonical_json, sha256_json
from qurylys.research.plan import (
    PLACEHOLDER,
    VariantRef,
    build_call_plan,
    derive_seed,
    expected_calls,
    plan_sha256,
    render_prompt,
    validate_template,
)


def refs(n_samples: int, prefix: str = "S") -> list[VariantRef]:
    return [
        VariantRef(uuid.uuid4(), f"{prefix}{i:02d}", "contract" if i % 2 else "boq", cond)
        for i in range(n_samples)
        for cond in CONDITIONS
    ]


def test_final_plan_has_540_unique_calls() -> None:
    plan = build_call_plan(refs(30), repetitions=3, order_seed=1)
    assert len(plan) == 540 == expected_calls(30, 3)
    assert len({c.key for c in plan}) == 540
    assert [c.order_position for c in plan] == list(range(540))


def test_pilot_plan_has_90_calls() -> None:
    assert len(build_call_plan(refs(5), 3, 1)) == 90


def test_order_is_deterministic_for_a_seed_and_independent_of_input_order() -> None:
    variants = refs(5)
    a = build_call_plan(variants, 3, order_seed=42)
    b = build_call_plan(list(reversed(variants)), 3, order_seed=42)
    assert [c.key for c in a] == [c.key for c in b]
    c = build_call_plan(variants, 3, order_seed=43)
    assert [x.key for x in a] != [x.key for x in c]
    assert plan_sha256(a) == plan_sha256(b) != plan_sha256(c)


def test_order_is_not_grouped_by_condition() -> None:
    """AC-09.9: a seeded permutation, not sorted/blocked by condition."""
    plan = build_call_plan(refs(30), 3, order_seed=derive_seed("exp", "order"))
    conds = [c.variant.condition for c in plan]
    assert conds != sorted(conds)
    longest = max(len(list(g)) for _, g in groupby(conds))
    assert longest <= 8  # a blocked order would give runs of 90
    same_neighbour = sum(a == b for a, b in pairwise(conds)) / (len(conds) - 1)
    assert 0.05 < same_neighbour < 0.35  # expectation for a random order is 1/6


def test_incomplete_or_duplicate_conditions_are_rejected() -> None:
    variants = refs(2)
    with pytest.raises(ValueError, match="lacks conditions"):
        build_call_plan(variants[:-1], 3, 1)
    with pytest.raises(ValueError, match="duplicate"):
        build_call_plan([*variants, variants[0]], 3, 1)


def test_derive_seed_matches_the_documented_formula() -> None:
    import hashlib

    expected = int(hashlib.sha256(b"qurylys/E1/order/v1").hexdigest()[:15], 16)
    assert derive_seed("E1", "order") == expected < 2**60
    assert len({derive_seed("E1", p) for p in ("order", "model", "bootstrap")}) == 3


TEMPLATE = {
    "contract": {"system": "Extract fields.", "user": 'Reply as {"a": 1}.\n' + PLACEHOLDER},
    "boq": {"system": "Extract lines.", "user": PLACEHOLDER},
}


def test_render_prompt_keeps_json_braces_and_changes_only_the_document() -> None:
    a = render_prompt(TEMPLATE, {"contract": {"type": "object"}}, "contract", "TEXT-A")
    b = render_prompt(TEMPLATE, {"contract": {"type": "object"}}, "contract", "TEXT-B")
    assert '{"a": 1}' in a.user and a.user.endswith("TEXT-A")
    assert a.system == b.system and a.json_schema == {"type": "object"}
    assert a.sha256 != b.sha256


def test_template_validation() -> None:
    assert validate_template(TEMPLATE) == []
    assert validate_template({}) == ["prompt template is empty"]
    bad = {"contract": {"system": "x", "user": "no placeholder"}}
    assert "exactly once" in validate_template(bad)[0]


def _config(**kw: object) -> ExperimentConfig:
    base: dict[str, object] = {
        "name": "E1",
        "path": "A",
        "provider": "mock",
        "model_id": "mock-1",
        "is_hosted": False,
        "hosted_opt_in": False,
        "params": {"temperature": 0.0, "top_p": 1.0, "max_tokens": 2048},
        "prompt_version": "v1",
        "prompt_template_text": copy.deepcopy(TEMPLATE),
        "output_schema": {"contract": {"type": "object"}},
        "call_order_seed": 1,
        "model_seed": 2,
        "bootstrap_seed": 3,
        "repetitions": 3,
        "bootstrap_resamples": 2000,
        "budget_cap_usd": Decimal("1.5"),
    }
    base.update(kw)
    return ExperimentConfig(**base)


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


def test_freeze_hash_is_stable_and_order_independent() -> None:
    h1 = sha256_json(_manifest(_config()))
    h2 = sha256_json(_manifest(_config()))
    assert h1 == h2 and len(h1) == 64
    # key order in params / templates must not matter
    shuffled = _config(
        params={"max_tokens": 2048, "top_p": 1.0, "temperature": 0.0},
        prompt_template_text={"boq": TEMPLATE["boq"], "contract": TEMPLATE["contract"]},
    )
    assert sha256_json(_manifest(shuffled)) == h1
    assert canonical_json({"b": 1, "a": "я"}) == '{"a":"я","b":1}'


@pytest.mark.parametrize(
    "mutate",
    [
        lambda: _manifest(_config(model_id="mock-2")),
        lambda: _manifest(_config(params={"temperature": 0.7, "top_p": 1.0, "max_tokens": 2048})),
        lambda: _manifest(_config(call_order_seed=9)),
        lambda: _manifest(_config(output_schema={"contract": {"type": "array"}})),
        lambda: _manifest(_config(), normalization_sha256="e" * 64),
        lambda: _manifest(_config(), scoring_sha256="e" * 64),
        lambda: _manifest(_config(), analysis_plan_sha256="e" * 64),
        lambda: _manifest(_config(), glossary_hash="e" * 64),
        lambda: _manifest(_config(), dataset={"content_hash": "e" * 64}),
        lambda: _manifest(_config(), software_versions={"python": "3.13"}),
    ],
)
def test_every_frozen_input_changes_the_hash(mutate) -> None:  # type: ignore[no-untyped-def]
    assert sha256_json(mutate()) != sha256_json(_manifest(_config()))


def test_one_byte_in_the_prompt_changes_the_hash() -> None:
    edited = copy.deepcopy(TEMPLATE)
    edited["contract"]["system"] += " "
    assert sha256_json(_manifest(_config(prompt_template_text=edited))) != sha256_json(
        _manifest(_config())
    )
