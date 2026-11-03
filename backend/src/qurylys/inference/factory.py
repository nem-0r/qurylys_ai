"""Build providers from ModelConfig + Settings. API keys come from SecretStr only."""

from __future__ import annotations

import httpx

from qurylys.core.config import Settings
from qurylys.inference.base import (
    CallPurpose,
    LedgerWriter,
    LlmCallError,
    LlmProvider,
    ModelConfig,
)
from qurylys.inference.budget import BudgetGuard
from qurylys.inference.mock import MockLlm
from qurylys.inference.openai_compat import OpenAICompatibleLlm


def build_provider(
    config: ModelConfig, settings: Settings, *, transport: httpx.BaseTransport | None = None
) -> LlmProvider:
    if config.provider == "mock":
        return MockLlm(config)
    if config.provider == "ollama":
        return OpenAICompatibleLlm(
            config,
            base_url=settings.ollama_base_url.rstrip("/") + "/v1",
            is_hosted=False,
            transport=transport,
        )
    if config.provider == "openai_compatible":
        base = config.extra.get("base_url") or settings.hosted_llm_base_url
        if not base:
            raise LlmCallError("openai_compatible needs extra.base_url or hosted_llm_base_url")
        return OpenAICompatibleLlm(
            config,
            base_url=str(base),
            is_hosted=bool(config.extra.get("is_hosted", True)),
            api_key=settings.hosted_llm_api_key,
            prices=settings.llm_prices,
            transport=transport,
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
