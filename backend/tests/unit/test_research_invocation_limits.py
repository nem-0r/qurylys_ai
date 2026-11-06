import math
from typing import Any

import pytest

from qurylys.db.research_models import ExperimentConfig
from qurylys.research.freeze import config_problems
from qurylys.research.invocation import invocation_config, params_problems, retry_policy
from qurylys.research.runner import RunnerSettings


def config(params: dict[str, Any]) -> ExperimentConfig:
    return ExperimentConfig(
        name="limits",
        provider="mock",
        model_id="mock",
        prompt_version="v1",
        params=params,
        output_schema={"contract": {"type": "object"}, "boq": {"type": "object"}},
        prompt_template_text={
            "contract": {"system": "x", "user": "{document_text}"},
            "boq": {"system": "x", "user": "{document_text}"},
        },
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"timeout_s": 1000},
        {"timeout_s": 0},
        {"timeout_s": -1},
        {"timeout_s": math.inf},
        {"timeout_s": math.nan},
        {"max_output_tokens": 1.5},
        {"max_output_tokens": -1},
        {"temperature": math.nan},
        {"top_p": math.inf},
        {"retry": {"max_attempts": 1.5}},
        {"retry": {"max_attempts": math.nan}},
        {"retry": {"max_attempts": True}},
        {"retry": {"max_attempts": "bad"}},
        {"retry": {"backoff_base_s": -1}},
        {"retry": {"backoff_base_s": math.inf}},
    ],
)
def test_invalid_params_are_cleanly_rejected_at_freeze_and_invocation(bad: dict[str, Any]) -> None:
    params = {
        "temperature": 0,
        "top_p": 1,
        "max_output_tokens": 1024,
        "retry": {"max_attempts": 3, "backoff_base_s": 1},
        **bad,
    }
    assert params_problems(params, frozen=True)
    assert config_problems(config(params))
    with pytest.raises(ValueError):
        invocation_config(config(params), 0)
    with pytest.raises(ValueError):
        retry_policy(config(params))


def test_valid_fractional_timing_and_sampling_are_not_silently_changed() -> None:
    params = {
        "temperature": 0.7,
        "top_p": 0.9,
        "timeout_s": 1.5,
        "max_output_tokens": 128,
        "retry": {"max_attempts": 2, "backoff_base_s": 0.5},
    }
    original = params.copy()
    assert params_problems(params, frozen=True) == []
    assert invocation_config(config(params), 0).timeout_s == 1.5
    assert retry_policy(config(params)) == (2, 0.5)
    assert params == original


@pytest.mark.parametrize("lease", [0, -1, 1899, math.inf, math.nan])
def test_runner_cannot_silently_shorten_or_invalidate_the_common_lease(lease: float) -> None:
    with pytest.raises(ValueError):
        RunnerSettings(orphan_timeout_s=lease)
