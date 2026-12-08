"""Effective invocation settings of research calls, derived only from the frozen config.

RESEARCH_DESIGN §12/§15.2: model identity and every parameter (temperature, top_p, max
tokens, output mode, thinking flag, retry policy, seed) are part of the freeze. The runner
therefore never trusts the provider it is handed: it builds the expected ``ModelConfig`` per
call from ``experiment_config`` (``model_seed + r`` included), asks the provider factory for a
provider with exactly that config and refuses to call if the provider reports anything else.
"""

import math
import re
from typing import Any

from qurylys.db.research_models import ExperimentConfig
from qurylys.inference.base import ModelConfig
from qurylys.research.limits import DEFAULT_LEASE_S, INVOCATION_MARGIN_S, MAX_ATTEMPTS
from qurylys.research.protocol import PROFILE_PARAM_KEY, PROFILES

# Keys accepted in experiment_config.params. Anything else would be silently ignored by the
# invocation, so it is refused (freeze) / fails the run (draft) instead.
# ``protocol_profile`` is the protocol profile a draft config is meant for
# (research.protocol.PROFILE_PARAM_KEY); it never reaches the ModelConfig.
PARAM_KEYS = frozenset(
    {"temperature", "top_p", "max_output_tokens", "timeout_s", "extra", "retry", PROFILE_PARAM_KEY}
)
# Keys that must be stated explicitly in a frozen config (no implicit defaults, §15.2).
REQUIRED_FROZEN_PARAMS = ("temperature", "top_p", "max_output_tokens", "retry")
RETRY_KEYS = frozenset({"max_attempts", "backoff_base_s"})
DEFAULT_RETRY: dict[str, Any] = {"max_attempts": 3, "backoff_base_s": 1.0}  # D21
DEFAULTS: dict[str, Any] = {
    "temperature": 0.0,
    "top_p": 1.0,
    "max_output_tokens": 2048,
    "timeout_s": 120.0,
}

_DIGEST = re.compile(r"^(?:sha256:)?[0-9a-f]{12,64}$")
_DATED = re.compile(r"(?:19|20)\d{2}-?\d{2}-?\d{2}")
_MUTABLE = re.compile(r"latest", re.IGNORECASE)


def params_problems(params: dict[str, Any] | None, *, frozen: bool) -> list[str]:
    p = params or {}
    problems = [f"unknown params key {k!r}" for k in sorted(set(p) - PARAM_KEYS)]
    if frozen:
        problems += [
            f"params.{k} must be stated explicitly" for k in REQUIRED_FROZEN_PARAMS if k not in p
        ]
    effective = {**DEFAULTS, **p}
    numeric: dict[str, float] = {}
    for key in ("temperature", "top_p", "timeout_s"):
        value = effective[key]
        try:
            valid = (
                not isinstance(value, bool)
                and isinstance(value, int | float)
                and math.isfinite(value)
            )
        except (ValueError, OverflowError):
            valid = False
        if not valid:
            problems.append(f"params.{key} must be a finite number")
        else:
            numeric[key] = float(value)
    if "temperature" in numeric and not 0 <= numeric["temperature"] <= 2:
        problems.append("params.temperature must be between 0 and 2")
    if "top_p" in numeric and not 0 < numeric["top_p"] <= 1:
        problems.append("params.top_p must be > 0 and <= 1")
    if "timeout_s" in numeric and numeric["timeout_s"] <= 0:
        problems.append("params.timeout_s must be > 0")
    output = effective["max_output_tokens"]
    if isinstance(output, bool) or not isinstance(output, int) or output < 1:
        problems.append("params.max_output_tokens must be a positive integer")
    retry = p.get("retry", DEFAULT_RETRY)
    if not isinstance(retry, dict) or set(retry) - RETRY_KEYS:
        problems.append("params.retry must be {max_attempts, backoff_base_s}")
    else:
        attempts = retry.get("max_attempts", DEFAULT_RETRY["max_attempts"])
        backoff = retry.get("backoff_base_s", DEFAULT_RETRY["backoff_base_s"])
        good_attempts = (
            not isinstance(attempts, bool)
            and isinstance(attempts, int)
            and 1 <= attempts <= MAX_ATTEMPTS
        )
        if not good_attempts:
            problems.append(
                f"params.retry.max_attempts must be an integer from 1 to {MAX_ATTEMPTS}"
            )
        try:
            good_backoff = (
                not isinstance(backoff, bool)
                and isinstance(backoff, int | float)
                and math.isfinite(backoff)
                and backoff >= 0
            )
        except (ValueError, OverflowError):
            good_backoff = False
        if not good_backoff:
            problems.append("params.retry.backoff_base_s must be a finite nonnegative number")
        if good_attempts and good_backoff and numeric.get("timeout_s", 0) > 0:
            # Two protocol requests may occur on json_schema -> json_object fallback.
            # This bounds DECLARED retry settings, not wall time: HTTP timeouts are
            # per I/O. The independent PostgreSQL live-call lock prevents reclaim.
            budget = 2 * attempts * numeric["timeout_s"] + backoff * (2 ** (attempts - 1) - 1)
            if budget > DEFAULT_LEASE_S - INVOCATION_MARGIN_S:
                problems.append("declared invocation retry budget exceeds the claim lease policy")
    if "extra" in p and not isinstance(p["extra"], dict):
        problems.append("params.extra must be an object")
    if PROFILE_PARAM_KEY in p and p[PROFILE_PARAM_KEY] not in PROFILES:
        problems.append(
            f"params.{PROFILE_PARAM_KEY} must be one of {sorted(PROFILES)}, "
            f"got {p[PROFILE_PARAM_KEY]!r}"
        )
    return problems


def model_identity_problems(
    provider: str, model_id: str, model_version: str | None, model_digest: str | None
) -> list[str]:
    """Refuse mutable model aliases at freeze (RD §12: exact snapshot / tag + digest).

    - ollama: a model digest is mandatory (a tag such as ``qwen3:latest`` can be re-pulled).
    - hosted / other: a pinned ``model_version`` (not 'latest'), or a dated snapshot id.
    - mock: deterministic offline stand-in, exempt.
    """
    if provider == "mock":
        return []
    if provider == "ollama":
        if not model_digest or not _DIGEST.match(model_digest.strip().lower()):
            return [f"ollama model {model_id!r} needs model_digest (sha256) — tags are mutable"]
        return []
    version = (model_version or "").strip()
    if version and not _MUTABLE.search(version):
        return []
    if not version and _DATED.search(model_id) and not _MUTABLE.search(model_id):
        return []
    return [
        f"model {model_id!r} is a mutable alias: freeze needs a dated snapshot id or a pinned "
        "model_version"
    ]


def retry_policy(config: ExperimentConfig) -> tuple[int, float]:
    problems = params_problems(config.params, frozen=False)
    if problems:
        raise ValueError("; ".join(problems))
    retry = {**DEFAULT_RETRY, **((config.params or {}).get("retry") or {})}
    return int(retry["max_attempts"]), float(retry["backoff_base_s"])


def invocation_config(config: ExperimentConfig, seed: int | None) -> ModelConfig:
    """The exact ModelConfig of one research call (frozen params + per-call seed)."""
    p = dict(config.params or {})
    problems = params_problems(p, frozen=False)
    if problems:
        raise ValueError("; ".join(problems))
    v = {**DEFAULTS, **p}
    return ModelConfig(
        provider=config.provider,
        model_id=config.model_id,
        model_version=config.model_version,
        temperature=float(v["temperature"]),
        top_p=float(v["top_p"]),
        max_output_tokens=int(v["max_output_tokens"]),
        timeout_s=float(v["timeout_s"]),
        seed=seed,
        extra=dict(v.get("extra") or {}),
    )


def invocation_mismatch(expected: ModelConfig, actual: ModelConfig) -> list[str]:
    """Names of effective settings where the provider differs from the frozen expectation."""
    e, a = expected.model_dump(mode="json"), actual.model_dump(mode="json")
    return [k for k in sorted(set(e) | set(a)) if e.get(k) != a.get(k)]
