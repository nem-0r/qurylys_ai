"""Chat-model construction from ModelConfig (ChatOpenAI against an OpenAI-compatible endpoint)."""

from __future__ import annotations

from decimal import Decimal

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_openai import ChatOpenAI
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from qurylys.agents.guard import GuardedChat
from qurylys.core.config import Settings
from qurylys.inference.base import LedgerWriter, LlmCallError, ModelConfig
from qurylys.inference.endpoint import (
    base_url_is_local,
    openai_compatible_endpoint,
    validate_extra_body,
)


class ChatSettings(BaseSettings):
    """QURYLYS_CHAT_*; no model configured => the chat endpoint answers 503."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="QURYLYS_CHAT_", extra="ignore")

    provider: str | None = None  # ollama | openai_compatible
    model_id: str | None = None
    temperature: float = 0.0
    max_output_tokens: int = 1024
    timeout_s: float = 60.0
    max_iterations: int = 6
    total_timeout_s: float = 60.0
    qdrant_url: str = "http://localhost:6333"
    trace_path: str | None = None  # JSONL tool-trace log

    def model_config_or_none(self) -> ModelConfig | None:
        if not self.provider or not self.model_id:
            return None
        return ModelConfig(
            provider=self.provider,
            model_id=self.model_id,
            temperature=self.temperature,
            max_output_tokens=self.max_output_tokens,
            # an in-flight call can never outlive the whole-turn deadline
            timeout_s=min(self.timeout_s, self.total_timeout_s),
        )


def build_chat_model(config: ModelConfig, settings: Settings) -> tuple[BaseChatModel, bool]:
    """Return (model, is_hosted). Retries are disabled: every paid call must be ledgered."""
    if config.provider == "ollama":
        base_url = settings.ollama_base_url.rstrip("/") + "/v1"
        api_key = SecretStr("ollama")  # Ollama ignores it; the SDK requires a non-empty value
        hosted = not base_url_is_local(base_url)  # remote Ollama counts as hosted
    elif config.provider == "openai_compatible":
        ep = openai_compatible_endpoint(config, settings)
        validate_extra_body(config.extra.get("extra_body"), hosted=ep.is_hosted)
        base_url = ep.base_url
        hosted = ep.is_hosted
        if ep.send_key:
            if settings.hosted_llm_api_key is None:
                raise LlmCallError("hosted_llm_api_key is not configured")
            api_key = settings.hosted_llm_api_key
        else:
            api_key = SecretStr("local")  # the SDK requires a non-empty value; never the real key
    else:
        raise LlmCallError(f"unsupported chat provider {config.provider!r}")
    model = ChatOpenAI(
        model=config.model_id,
        base_url=base_url,
        api_key=api_key,
        temperature=config.temperature,
        max_tokens=config.max_output_tokens,
        timeout=config.timeout_s,
        max_retries=0,
        seed=config.seed,
    )
    return model, hosted


def build_guarded_chat(
    config: ModelConfig,
    settings: Settings,
    ledger: LedgerWriter,
    *,
    project_id: str,
    project_allows_hosted: bool,
) -> GuardedChat:
    model, hosted = build_chat_model(config, settings)
    return GuardedChat(
        model,
        config,
        ledger,
        is_hosted=hosted,
        hosted_enabled=settings.hosted_llm_enabled and project_allows_hosted,
        budget_usd=Decimal(str(settings.hosted_llm_budget_usd)),
        prices=settings.llm_prices,
        project_id=project_id,
    )
