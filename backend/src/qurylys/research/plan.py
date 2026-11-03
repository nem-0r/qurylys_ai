"""Pure call-plan logic: no DB, no provider. Deterministic given (variants, repetitions, seed)."""

import hashlib
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from qurylys.db.research_models import CONDITIONS
from qurylys.research.hashing import canonical_json, sha256_json

PLACEHOLDER = "{document_text}"


@dataclass(frozen=True)
class VariantRef:
    variant_id: uuid.UUID
    sample_ref: str  # research_sample.source_doc_ref
    doc_type: str
    condition: str


@dataclass(frozen=True)
class PlannedCall:
    order_position: int
    variant: VariantRef
    repetition_index: int

    @property
    def key(self) -> tuple[str, str, int]:
        return (self.variant.sample_ref, self.variant.condition, self.repetition_index)


def derive_seed(experiment: str, purpose: str) -> int:
    """D23: seed = int(SHA-256("qurylys/<experiment>/<purpose>/v1")[:15], 16) (60 bits)."""
    digest = hashlib.sha256(f"qurylys/{experiment}/{purpose}/v1".encode()).hexdigest()
    return int(digest[:15], 16)


def expected_calls(n_samples: int, repetitions: int) -> int:
    return n_samples * len(CONDITIONS) * repetitions


def build_call_plan(
    variants: Sequence[VariantRef], repetitions: int, order_seed: int
) -> list[PlannedCall]:
    """Samples x 6 conditions x repetitions, in one seeded random permutation (PCG64).

    Raises ValueError if a sample lacks a condition or has a duplicate one: the plan must be
    complete before any call is made (AC-09.1).
    """
    by_sample: dict[str, dict[str, VariantRef]] = defaultdict(dict)
    for v in variants:
        if v.condition not in CONDITIONS:
            raise ValueError(f"unknown condition {v.condition!r}")
        if v.condition in by_sample[v.sample_ref]:
            raise ValueError(f"duplicate condition {v.condition} for sample {v.sample_ref}")
        by_sample[v.sample_ref][v.condition] = v
    for ref, conds in by_sample.items():
        missing = [c for c in CONDITIONS if c not in conds]
        if missing:
            raise ValueError(f"sample {ref} lacks conditions: {', '.join(missing)}")

    # Canonical (input-order independent) base order, then the seeded permutation.
    base = [
        (by_sample[ref][cond], rep)
        for ref in sorted(by_sample)
        for cond in CONDITIONS
        for rep in range(repetitions)
    ]
    perm = np.random.Generator(np.random.PCG64(order_seed)).permutation(len(base))
    return [
        PlannedCall(
            order_position=pos, variant=base[int(idx)][0], repetition_index=base[int(idx)][1]
        )
        for pos, idx in enumerate(perm)
    ]


def plan_sha256(plan: Sequence[PlannedCall]) -> str:
    """Hash of the ordered list of call keys (freeze manifest, RESEARCH_DESIGN 15.2)."""
    return sha256_json([list(c.key) for c in plan])


@dataclass(frozen=True)
class RenderedPrompt:
    system: str
    user: str
    json_schema: dict[str, Any]
    text: str  # canonical JSON of {system, user}: the exact payload stored on the model_call
    sha256: str


def validate_template(template: Mapping[str, Any]) -> list[str]:
    """Problems with a prompt template ({doc_type: {system, user}}); empty list = fine."""
    problems: list[str] = []
    if not template:
        return ["prompt template is empty"]
    for doc_type, part in template.items():
        if not isinstance(part, Mapping) or not isinstance(part.get("system"), str):
            problems.append(f"{doc_type}: 'system' must be a string")
            continue
        user = part.get("user")
        if not isinstance(user, str) or user.count(PLACEHOLDER) != 1:
            problems.append(f"{doc_type}: 'user' must contain {PLACEHOLDER} exactly once")
    return problems


def render_prompt(
    template: Mapping[str, Any],
    output_schema: Mapping[str, Any] | None,
    doc_type: str,
    document_text: str,
) -> RenderedPrompt:
    """Instructions are identical across conditions; only the document text differs.

    Plain str.replace (not str.format): templates contain literal JSON braces.
    """
    part = template[doc_type]
    system = str(part["system"])
    user = str(part["user"]).replace(PLACEHOLDER, document_text)
    schema = dict((output_schema or {}).get(doc_type, {}))
    text = canonical_json({"system": system, "user": user})
    return RenderedPrompt(system, user, schema, text, hashlib.sha256(text.encode()).hexdigest())
