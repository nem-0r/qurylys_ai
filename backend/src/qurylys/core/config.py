"""Application settings loaded from environment variables (12-factor style)."""

import re
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

_MASK_RE = re.compile(r"(://[^:/@]*:)[^@]*@")

# backend/ directory: relative paths in settings resolve here, never against the process cwd.
BACKEND_DIR = Path(__file__).resolve().parents[3]


class ModelPrice(BaseModel):
    """USD per 1M tokens. Filled by the owner from the provider pricing page; never hardcoded."""

    input_per_1m: Decimal = Field(ge=0)
    output_per_1m: Decimal = Field(ge=0)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="QURYLYS_", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "postgresql+psycopg://qurylys:qurylys@localhost:5432/qurylys"
    redis_url: str = "redis://localhost:6379/0"

    cors_origins: list[str] = ["http://localhost:3000"]

    storage_min_free_bytes: int = Field(default=256 * 1024**2, ge=0)
    storage_max_bytes: int = Field(default=50 * 1024**3, ge=0)

    # used_bytes is cached; the tree is walked at most once per TTL (never under the lock).
    storage_usage_ttl_s: float = Field(default=45.0, ge=0)

    storage_root: Path = Path("../var/storage")

    @field_validator("storage_root")
    @classmethod
    def _resolve_storage_root(cls, v: Path) -> Path:
        return v if v.is_absolute() else (BACKEND_DIR / v).resolve()

    # Package inspection: total wall budget for one run (documents left over are reported as
    # not_checked/deadline_exceeded). A single native step may overshoot by its own timeout.
    package_inspection_deadline_s: float = Field(default=90.0, gt=0)
    # EXPERIMENTAL seal/signature *presence candidates* (never authenticity). Default OFF.
    package_presence_enabled: bool = False

    max_upload_bytes: int = Field(default=25 * 1024 * 1024, gt=0)

    # External model providers are opt-in. Keys are never logged.
    hosted_llm_enabled: bool = False
    hosted_llm_api_key: SecretStr | None = None
    hosted_llm_budget_usd: float = Field(default=3.0, ge=0)  # DECISIONS D27: pilot gate $3
    hosted_llm_base_url: str | None = None  # e.g. an OpenAI-compatible /v1 endpoint
    # model_id -> price; env QURYLYS_LLM_PRICES as JSON {id: {input_per_1m, output_per_1m}}
    llm_prices: dict[str, ModelPrice] = Field(default_factory=dict)

    job_max_attempts: int = Field(default=3, ge=1)
    pipeline_runner: Literal["pymupdf", "unconfigured"] = "pymupdf"

    ollama_base_url: str = "http://localhost:11434"

    # LLM fallback for contract fields the rules left not_found (ADR-002). Only runs for jobs
    # started with methods ["rule", "llm"]. Local Ollama by default; hosted needs
    # hosted_llm_enabled AND project.allow_hosted_llm.
    extraction_llm_provider: Literal["ollama", "openai_compatible", "mock"] = "ollama"
    extraction_llm_model_id: str = "qwen3:4b-instruct-2507-q4_K_M"
    extraction_llm_base_url: str | None = None  # openai_compatible only
    extraction_llm_max_chars: int = Field(default=30000, ge=500)
    extraction_llm_max_output_tokens: int = Field(default=512, ge=64)
    extraction_llm_timeout_s: float = Field(default=120.0, gt=0)
    extraction_llm_seed: int | None = 0

    # --- security hardening (docs/SECURITY_HARDENING.md) ---
    # Single-tenant bearer token. Unset = open API (local dev only; loud warning when env != dev).
    api_token: SecretStr | None = None
    # Hosted OpenAI-compatible endpoints must be https and their host must be listed here; the
    # API key is only ever sent to such hosts. Loopback hosts are local (never hosted, no key).
    hosted_llm_allowed_hosts: list[str] = [
        "api.openai.com",
        "openrouter.ai",
        "generativelanguage.googleapis.com",
    ]

    # Child-process isolation of PDF parsing (RLIMIT_AS / RLIMIT_CPU + wall clock). On macOS
    # RLIMIT_AS is not enforced by the kernel; the CPU and wall limits still are.
    pipeline_isolation: bool = True
    pipeline_memory_limit_mb: int = Field(default=3072, ge=64)
    pipeline_cpu_limit_s: int = Field(default=600, ge=1)
    pipeline_wall_timeout_s: float = Field(default=900.0, gt=0)
    upload_inspect_memory_limit_mb: int = Field(default=1024, ge=64)
    upload_inspect_timeout_s: float = Field(default=30.0, gt=0)

    # Global resource caps (0 disables a cap).
    max_json_body_bytes: int = Field(default=1024 * 1024, gt=0)
    max_documents_per_project: int = Field(default=500, ge=0)
    max_project_storage_bytes: int = Field(default=5 * 1024**3, ge=0)
    max_active_jobs: int = Field(default=200, ge=0)
    max_concurrent_uploads: int = Field(default=4, ge=0)
    max_concurrent_chats: int = Field(default=4, ge=0)

    sweeper_interval_s: int = Field(default=60, ge=5)

    # --- observability (docs/OPERATIONS.md) ---
    # Workers write a Redis heartbeat; /health/ready reports it. Absent workers/beat are
    # "degraded" (HTTP 200) unless this is true (prod compose), then HTTP 503.
    health_require_workers: bool = False
    worker_heartbeat_interval_s: float = Field(default=15.0, gt=0)
    worker_heartbeat_ttl_s: int = Field(default=60, ge=5)
    beat_heartbeat_interval_s: float = Field(default=30.0, gt=0)
    beat_heartbeat_ttl_s: int = Field(default=150, ge=5)
    metrics_enabled: bool = True
    metrics_cache_ttl_s: float = Field(default=15.0, ge=0)

    def __repr_args__(self):  # type: ignore[no-untyped-def]
        """Mask credentials embedded in URLs so repr()/logging never leaks them."""
        for name, value in super().__repr_args__():
            if name in ("database_url", "redis_url") and isinstance(value, str):
                value = mask_url(value)
            yield name, value


def mask_url(url: str) -> str:
    """Replace the password in a URL with ``***`` (best effort, never raises)."""
    try:
        return make_url(url).render_as_string(hide_password=True)
    except Exception:
        return _MASK_RE.sub(r"\1***@", url)


@lru_cache
def get_settings() -> Settings:
    return Settings()
