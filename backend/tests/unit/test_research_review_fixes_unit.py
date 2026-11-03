"""Regression tests for the Codex research review (runner/Celery/freeze rules, no database)."""

import pytest

from qurylys.core.config import get_settings
from qurylys.db.research_models import ExperimentConfig
from qurylys.research import tasks
from qurylys.research.invocation import (
    invocation_config,
    invocation_mismatch,
    model_identity_problems,
    params_problems,
    retry_policy,
)
from qurylys.research.ledger import DbLedgerWriter
from qurylys.research.providers import ProviderRefusedError, build_provider_factory
from qurylys.research.runner import RunnerSettings, RunSummary


def _config(**kw: object) -> ExperimentConfig:
    base: dict[str, object] = {
        "name": "u",
        "provider": "mock",
        "model_id": "mock-1",
        "prompt_version": "v1",
        "params": {
            "temperature": 0.0,
            "top_p": 1.0,
            "max_output_tokens": 1024,
            "retry": {"max_attempts": 2, "backoff_base_s": 0.5},
            "extra": {"response_mode": "json_object"},
        },
        "model_seed": 100,
    }
    base.update(kw)
    return ExperimentConfig(**base)


# --- #6 / #7 effective invocation from the frozen config -------------------------------------


def test_review6_invocation_is_derived_from_frozen_params_and_seed() -> None:
    cfg = invocation_config(_config(), 102)
    assert (cfg.temperature, cfg.top_p, cfg.max_output_tokens, cfg.seed) == (0.0, 1.0, 1024, 102)
    assert cfg.extra == {"response_mode": "json_object"}
    assert retry_policy(_config()) == (2, 0.5)
    hot = cfg.model_copy(update={"temperature": 0.7, "seed": None})
    assert invocation_mismatch(cfg, hot) == ["seed", "temperature"]
    with pytest.raises(ValueError, match="unknown params"):
        invocation_config(_config(params={"temperature": 0, "strict": True}), 1)


def test_review7_production_factory_applies_the_per_call_seed() -> None:
    factory = build_provider_factory(
        _config(),
        "mock",
        get_settings(),
        DbLedgerWriter(None),
        confirmed_hosted=False,  # type: ignore[arg-type]
    )
    for seed in (100, 101, 102):
        assert factory(invocation_config(_config(), seed)).config.seed == seed
    with pytest.raises(ProviderRefusedError):
        build_provider_factory(
            _config(),
            "ollama",
            get_settings(),
            DbLedgerWriter(None),
            confirmed_hosted=False,  # type: ignore[arg-type]
        )


# --- #24 mutable aliases / #6 explicit params at freeze --------------------------------------


@pytest.mark.parametrize(
    ("provider", "model_id", "version", "digest", "ok"),
    [
        ("ollama", "qwen3:latest", None, None, False),
        ("ollama", "qwen3:8b", None, None, False),  # tag without digest is mutable
        ("ollama", "qwen3:latest", None, "sha256:" + "ab" * 32, True),
        ("openai_compatible", "gpt-mini", None, None, False),
        ("openai_compatible", "gpt-mini-latest", "latest", None, False),
        ("openai_compatible", "gpt-mini-2025-08-07", None, None, True),
        ("openai_compatible", "gpt-mini", "2025-08-07", None, True),
        ("mock", "mock-1", None, None, True),
    ],
)
def test_review24_model_identity_rules(
    provider: str, model_id: str, version: str | None, digest: str | None, ok: bool
) -> None:
    assert (model_identity_problems(provider, model_id, version, digest) == []) is ok


def test_review6_frozen_params_must_be_explicit_and_known() -> None:
    assert params_problems(_config().params, frozen=True) == []
    problems = params_problems({"temperature": 0, "num_ctx": 8192}, frozen=True)
    assert "unknown params key 'num_ctx'" in problems
    assert any("max_output_tokens" in p for p in problems)
    assert any("retry" in p for p in problems)


# --- #22 / #23 Celery ------------------------------------------------------------------------


def test_review22_worker_has_a_production_factory_without_cli_registration() -> None:
    tasks.register_provider_factory(None)
    factory = tasks.get_provider_factory()  # no CLI registration happened in this process
    assert factory.__qualname__ == "default_factory.<locals>.factory"
    custom = lambda _cid: None  # noqa: E731
    tasks.register_provider_factory(custom)  # type: ignore[arg-type]
    assert tasks.get_provider_factory() is custom
    tasks.register_provider_factory(None)


def test_review23_young_orphan_schedules_a_delayed_continuation() -> None:
    settings = RunnerSettings(orphan_timeout_s=1900.0)
    orphan_only = RunSummary(remaining=1, pending=0, started=1, status="in_progress")
    assert tasks.continuation_countdown(orphan_only, settings) == pytest.approx(1960.0)
    more = RunSummary(remaining=5, pending=5, status="in_progress", stopped_by="max_calls")
    assert tasks.continuation_countdown(more, settings) == 0.0
    done = RunSummary(remaining=0, status="completed")
    assert tasks.continuation_countdown(done, settings) is None
    paused = RunSummary(remaining=3, pending=2, started=1, status="paused", stopped_by="paused")
    assert tasks.continuation_countdown(paused, settings) is None
