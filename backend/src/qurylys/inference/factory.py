"""Build providers from ModelConfig + Settings. API keys come from SecretStr only."""

from __future__ import annotations

import httpx

from qurylys.core.config import Settings
from qurylys.inference.base import (
    CallPurpose,
    LedgerWriter,
    LlmProvider,
    ModelConfig,
)
from qurylys.inference.budget import BudgetGuard
from qurylys.inference.endpoint import openai_compatible_endpoint
from qurylys.inference.mock import MockLlm
from qurylys.inference.openai_compat import OpenAICompatibleLlm


def build_provider(
    config: ModelConfig,
    settings: Settings,
    *,
    transport: httpx.BaseTransport | None = None,
    allow_output_mode_fallback: bool = True,
) -> LlmProvider:
    if config.provider == "mock":
        return MockLlm(config)
    if config.provider == "ollama":
        return OpenAICompatibleLlm(
            config,
            base_url=settings.ollama_base_url.rstrip("/") + "/v1",
            is_hosted=False,
            transport=transport,
            allow_output_mode_fallback=allow_output_mode_fallback,
        )
    if config.provider == "openai_compatible":
        ep = openai_compatible_endpoint(config, settings)
        return OpenAICompatibleLlm(
            config,
            base_url=ep.base_url,
            is_hosted=ep.is_hosted,
            api_key=settings.hosted_llm_api_key if ep.send_key else None,
            prices=settings.llm_prices,
            transport=transport,
            allow_output_mode_fallback=allow_output_mode_fallback,
        )
    raise ValueError(f"unknown provider {config.provider!r}")


def build_guarded_provider(
    config: ModelConfig,
    settings: Settings,
    ledger: LedgerWriter,
    *,
    purpose: CallPurpose = CallPurpose.RESEARCH,
    transport: httpx.BaseTransport | None = None,
) -> BudgetGuard:
    return BudgetGuard(
        build_provider(config, settings, transport=transport),
        ledger,
        hosted_enabled=settings.hosted_llm_enabled,
        budget_usd=settings.hosted_llm_budget_usd,
        prices=settings.llm_prices,
        purpose=purpose,
    )
