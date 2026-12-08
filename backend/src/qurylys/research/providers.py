"""Provider factories for research runs (shared by the CLI and the Celery worker).

A factory maps the exact per-call ``ModelConfig`` (frozen params + ``model_seed + r``, see
``invocation.py``) to a provider configured with exactly that config, so the seed and every
other parameter reach the model. The runner verifies the returned provider's config.
"""

import json
import logging
import uuid
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from qurylys.core.config import Settings, get_settings
from qurylys.db.research_models import ExperimentConfig, ResearchDataset
from qurylys.inference.base import (
    CallPurpose,
    HeldReservation,
    LedgerEntry,
    LlmProvider,
    LlmResponse,
    ModelConfig,
    StructuredRequest,
)
from qurylys.inference.budget import BudgetGuard
from qurylys.inference.factory import build_provider
from qurylys.inference.mock import MockLlm
from qurylys.research.errors import ModelIdentityError, NotFoundError, ResearchError
from qurylys.research.ledger import DbLedgerWriter
from qurylys.research.model_identity import (
    DigestFetcher,
    normalize_digest,
    ollama_digest_fetcher,
)
from qurylys.research.protocol import (
    THESIS_PROFILE_ID,
    UnknownProfileError,
    profile_or_fallback,
)

log = logging.getLogger(__name__)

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


class ResearchLedger:
    """Ledger handed to the BudgetGuard of a research provider. The guard RESERVES budget through
    the DB (cross-process, advisory-locked) but never records or releases: the runner writes the
    attempt row, the terminal result and the reservation release in ONE transaction (a second
    writer would double-count, a separate release would open a gap)."""

    def __init__(self, real: DbLedgerWriter) -> None:
        self._real = real

    def record(self, entry: LedgerEntry) -> None:
        return None

    def hosted_spend_usd(self) -> Decimal:
        return self._real.hosted_spend_usd()

    def reserve(
        self,
        purpose: str,
        estimate_usd: Decimal,
        budget_usd: Decimal,
        *,
        provider: str | None = None,
        model_id: str | None = None,
    ) -> Any:
        return self._real.reserve(
            purpose, estimate_usd, budget_usd, provider=provider, model_id=model_id
        )

    def release(self, reservation_id: Any) -> None:  # pragma: no cover - guard retains instead
        self._real.release(reservation_id)


SpendOnlyLedger = ResearchLedger  # old name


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

    def take_held_reservation(self) -> HeldReservation | None:
        take = getattr(self._inner, "take_held_reservation", None)
        held: HeldReservation | None = take() if callable(take) else None
        return held

    def complete_structured(self, request: StructuredRequest) -> LlmResponse:
        resp: LlmResponse = self._inner.complete_structured(request)
        if resp.cost_usd is None and self.is_hosted:
            resp = resp.model_copy(update={"cost_usd": self._inner.estimate_cost_usd(request)})
        return resp


class DigestVerified:
    """Refuses to call a local model whose served digest differs from the frozen one (#14)."""

    def __init__(self, inner: LlmProvider, expected_digest: str, fetch: DigestFetcher) -> None:
        self._inner = inner
        self._expected = normalize_digest(expected_digest)
        self._fetch = fetch

    @property
    def config(self) -> ModelConfig:
        return self._inner.config

    @property
    def is_hosted(self) -> bool:
        return self._inner.is_hosted

    def complete_structured(self, request: StructuredRequest) -> LlmResponse:
        model_id = self._inner.config.model_id
        actual = normalize_digest(self._fetch(model_id))
        if actual != self._expected:
            raise ModelIdentityError(
                f"served model {model_id!r} digest {actual or 'unknown'} != frozen "
                f"{self._expected}; refusing to call"
            )
        return self._inner.complete_structured(request)


def build_provider_factory(
    config: ExperimentConfig,
    kind: str,
    settings: Settings,
    ledger: DbLedgerWriter,
    *,
    confirmed_hosted: bool,
    transport: httpx.BaseTransport | None = None,
    dataset_kind: str | None = None,
) -> ProviderFactory:
    """Factory for ``config`` (kind = mock | ollama | hosted); refuses unsafe hosted use.

    ``dataset_kind`` (kind of the run's dataset, if known): an unknown/changed protocol
    profile falls back to product_default with a warning for pilot/draft use, but is refused
    for a final dataset."""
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
    try:
        profile, _ = profile_or_fallback(config, dataset_kind=dataset_kind, warn=log.warning)
    except UnknownProfileError as exc:
        raise ProviderRefusedError(f"protocol profile: {exc}") from exc
    strict_output_mode = profile.id == THESIS_PROFILE_ID

    def build(cfg: ModelConfig) -> LlmProvider:
        return build_provider(
            cfg, settings, transport=transport, allow_output_mode_fallback=not strict_output_mode
        )

    def make(cfg: ModelConfig) -> LlmProvider:
        key = json.dumps(cfg.model_dump(mode="json"), sort_keys=True)
        if key not in cache:
            if kind == "mock":
                cache[key] = DefaultMock(cfg)
            elif kind == "ollama":
                local = build(cfg)
                cache[key] = (
                    DigestVerified(
                        local,
                        config.model_digest,
                        ollama_digest_fetcher(settings.ollama_base_url, transport=transport),
                    )
                    if config.model_digest
                    else local
                )
            else:
                cache[key] = CostFilling(
                    BudgetGuard(
                        build(cfg),
                        ResearchLedger(ledger),
                        hosted_enabled=settings.hosted_llm_enabled,
                        budget_usd=settings.hosted_llm_budget_usd,
                        prices=settings.llm_prices,
                        purpose=CallPurpose.RESEARCH,
                        retain_reservation=True,
                    )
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
            bound = (config.freeze_manifest or {}).get("dataset") or {}
            dataset_kind = (
                s.scalar(
                    select(ResearchDataset.kind).where(
                        ResearchDataset.id == uuid.UUID(str(bound["dataset_id"]))
                    )
                )
                if bound.get("dataset_id")
                else None
            )
            s.expunge_all()
        if config.provider not in reverse:
            raise ProviderRefusedError(f"unknown provider {config.provider!r}")
        return build_provider_factory(
            config,
            reverse[config.provider],
            get_settings(),
            DbLedgerWriter(sf),
            confirmed_hosted=config.hosted_opt_in,
            dataset_kind=dataset_kind,
        )

    return factory
