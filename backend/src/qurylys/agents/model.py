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
            timeout_s=self.timeout_s,
        )


def build_chat_model(config: ModelConfig, settings: Settings) -> tuple[BaseChatModel, bool]:
    """Return (model, is_hosted). Retries are disabled: every paid call must be ledgered."""
    if config.provider == "ollama":
        base_url = settings.ollama_base_url.rstrip("/") + "/v1"
        api_key = SecretStr("ollama")  # Ollama ignores it; the SDK requires a non-empty value
        hosted = False
    elif config.provider == "openai_compatible":
        base = config.extra.get("base_url") or settings.hosted_llm_base_url
        if not base:
            raise LlmCallError("openai_compatible needs extra.base_url or hosted_llm_base_url")
        base_url = str(base)
        if settings.hosted_llm_api_key is None:
            raise LlmCallError("hosted_llm_api_key is not configured")
        api_key = settings.hosted_llm_api_key
        hosted = bool(config.extra.get("is_hosted", True))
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
