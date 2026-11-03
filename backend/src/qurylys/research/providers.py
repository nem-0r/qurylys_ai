"""Provider factories for research runs (shared by the CLI and the Celery worker).

A factory maps the exact per-call ``ModelConfig`` (frozen params + ``model_seed + r``, see
``invocation.py``) to a provider configured with exactly that config, so the seed and every
other parameter reach the model. The runner verifies the returned provider's config.
"""

import json
import uuid
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from qurylys.core.config import Settings, get_settings
from qurylys.db.research_models import ExperimentConfig
from qurylys.inference.base import (
    LedgerEntry,
    LlmProvider,
    LlmResponse,
    ModelConfig,
    StructuredRequest,
)
from qurylys.inference.factory import build_guarded_provider, build_provider
from qurylys.inference.mock import MockLlm
from qurylys.research.errors import NotFoundError, ResearchError
from qurylys.research.ledger import DbLedgerWriter

PROVIDER_FOR_KIND = {"mock": "mock", "ollama": "ollama", "hosted": "openai_compatible"}
ProviderFactory = Callable[[ModelConfig], LlmProvider]


class ProviderRefusedError(ResearchError):
    slug = "provider-refused"
    status = 409


class DefaultMock:
    """Offline plumbing smoke: answers every call with an all-null record (scores as missing)."""

    def __init__(self, cfg: ModelConfig) -> None:
        self._inner = MockLlm(cfg)

    @property
    def config(self) -> ModelConfig:
        return self._inner.config

    @property
    def is_hosted(self) -> bool:
        return False

    def complete_structured(self, request: StructuredRequest) -> LlmResponse:
        self._inner.enqueue({"lines": []} if request.schema_name == "boq" else {})
        return self._inner.complete_structured(request)


class SpendOnlyLedger:
    """BudgetGuard reads spend from the DB but does not write: the runner already records every
    attempt (with run/call ids); a second writer would double-count hosted spend."""

    def __init__(self, real: DbLedgerWriter) -> None:
        self._real = real

    def record(self, entry: LedgerEntry) -> None:
        return None

    def hosted_spend_usd(self) -> Decimal:
        return self._real.hosted_spend_usd()


class CostFilling:
    """Hosted response without usage -> charge the guard's pessimistic estimate, so the ledger
    (and therefore the budget cap) never sees a free hosted call."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    @property
    def config(self) -> ModelConfig:
        cfg: ModelConfig = self._inner.config
        return cfg

    @property
    def is_hosted(self) -> bool:
        return bool(self._inner.is_hosted)

    def complete_structured(self, request: StructuredRequest) -> LlmResponse:
        resp: LlmResponse = self._inner.complete_structured(request)
        if resp.cost_usd is None and self.is_hosted:
            resp = resp.model_copy(update={"cost_usd": self._inner.estimate_cost_usd(request)})
        return resp


def build_provider_factory(
    config: ExperimentConfig,
    kind: str,
    settings: Settings,
    ledger: DbLedgerWriter,
    *,
    confirmed_hosted: bool,
) -> ProviderFactory:
    """Factory for ``config`` (kind = mock | ollama | hosted); refuses unsafe hosted use."""
    if PROVIDER_FOR_KIND.get(kind) != config.provider:
        raise ProviderRefusedError(
            f"--provider {kind} does not match config provider {config.provider!r}"
        )
    if kind == "hosted":
        if not confirmed_hosted:
            raise ProviderRefusedError("hosted provider needs the explicit --i-confirm-hosted flag")
        if not (config.is_hosted and config.hosted_opt_in):
            raise ProviderRefusedError("config must be is_hosted with hosted_opt_in")
        if not settings.hosted_llm_enabled:
            raise ProviderRefusedError("hosted calls are disabled (QURYLYS_HOSTED_LLM_ENABLED)")
    cache: dict[str, LlmProvider] = {}

    def make(cfg: ModelConfig) -> LlmProvider:
        key = json.dumps(cfg.model_dump(mode="json"), sort_keys=True)
        if key not in cache:
            if kind == "mock":
                cache[key] = DefaultMock(cfg)
            elif kind == "ollama":
                cache[key] = build_provider(cfg, settings)
            else:
                cache[key] = CostFilling(
                    build_guarded_provider(cfg, settings, SpendOnlyLedger(ledger))
                )
        return cache[key]

    return make


def default_factory(sf: sessionmaker[Session]) -> Callable[[uuid.UUID], ProviderFactory]:
    """Production factory for the Celery worker: config_id -> provider factory. Hosted use is
    confirmed by the config's own hosted_opt_in; the runner re-checks the dataset permission."""
    reverse = {v: k for k, v in PROVIDER_FOR_KIND.items()}

    def factory(config_id: uuid.UUID) -> ProviderFactory:
        with sf() as s:
            config = s.get(ExperimentConfig, config_id)
            if config is None:
                raise NotFoundError("config not found")
            s.expunge_all()
        if config.provider not in reverse:
            raise ProviderRefusedError(f"unknown provider {config.provider!r}")
        return build_provider_factory(
            config,
            reverse[config.provider],
            get_settings(),
            DbLedgerWriter(sf),
            confirmed_hosted=config.hosted_opt_in,
        )

    return factory
