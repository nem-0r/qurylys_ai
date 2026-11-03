"""Application settings loaded from environment variables (12-factor style)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="QURYLYS_", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "postgresql+psycopg://qurylys:qurylys@localhost:5432/qurylys"
    redis_url: str = "redis://localhost:6379/0"

    cors_origins: list[str] = ["http://localhost:3000"]

    storage_root: Path = Path("../var/storage")
    max_upload_bytes: int = Field(default=25 * 1024 * 1024, gt=0)

    # External model providers are opt-in. Keys are never logged.
    hosted_llm_enabled: bool = False
    hosted_llm_api_key: SecretStr | None = None
    hosted_llm_budget_usd: float = Field(default=20.0, ge=0)

    job_max_attempts: int = Field(default=3, ge=1)
    pipeline_runner: Literal["pymupdf", "unconfigured"] = "pymupdf"

    ollama_base_url: str = "http://localhost:11434"


@lru_cache
def get_settings() -> Settings:
    return Settings()
