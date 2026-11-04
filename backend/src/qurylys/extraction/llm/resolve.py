"""Which jobs run the LLM stage, and with which provider.

The job row has no `methods` column, so the API leaves a small marker in the `derived` storage
area next to the original (one active job per document makes document-keyed state safe). The
worker finds it from the PDF path alone: <root>/originals/<project>/<document>/original.pdf.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from pathlib import Path

import structlog
from sqlalchemy.orm import Session, sessionmaker

from qurylys.core.config import Settings, get_settings
from qurylys.db.models import Project
from qurylys.inference.base import (
    CallPurpose,
    LedgerWriter,
    LlmCallError,
    LlmProvider,
    ModelConfig,
)
from qurylys.inference.budget import BudgetGuard
from qurylys.inference.factory import build_provider
from qurylys.storage.base import Storage

log = structlog.get_logger()

MARKER_NAME = "extraction_methods.json"
ProviderFactory = Callable[[Path], "tuple[LlmProvider | None, str | None]"]


def marker_key(project_id: uuid.UUID | str, document_id: uuid.UUID | str) -> str:
    return f"{project_id}/{document_id}/{MARKER_NAME}"


def write_requested_methods(
    storage: Storage,
    project_id: uuid.UUID | str,
    document_id: uuid.UUID | str,
    methods: list[str],
) -> None:
    staged = storage.stage([json.dumps({"methods": methods}).encode()], max_bytes=4096)
    storage.promote(staged, "derived", marker_key(project_id, document_id))


def _ids_from_path(pdf_path: Path) -> tuple[Path, str, str] | None:
    p = pdf_path.resolve()
    if len(p.parents) < 4 or p.parents[2].name != "originals":
        return None
    return p.parents[3], p.parents[1].name, p.parents[0].name  # root, project, document


def requested_methods(pdf_path: Path) -> tuple[str, ...]:
    """Methods requested for this document's current job; ("rule",) when no marker exists."""
    ids = _ids_from_path(pdf_path)
    if ids is None:
        return ("rule",)
    root, project, document = ids
    marker = root / "derived" / marker_key(project, document)
    try:
        data = json.loads(marker.read_text())
        methods = [m for m in data["methods"] if m in ("rule", "llm")]
    except (OSError, ValueError, KeyError, TypeError):
        return ("rule",)
    return tuple(methods) or ("rule",)


def model_config(settings: Settings) -> ModelConfig:
    extra = {}
    if settings.extraction_llm_provider == "openai_compatible" and settings.extraction_llm_base_url:
        extra["base_url"] = settings.extraction_llm_base_url
    return ModelConfig(
        provider=settings.extraction_llm_provider,
        model_id=settings.extraction_llm_model_id,
        temperature=0.0,
        max_output_tokens=settings.extraction_llm_max_output_tokens,
        seed=settings.extraction_llm_seed,
        timeout_s=settings.extraction_llm_timeout_s,
        extra=extra,
    )


def default_provider_factory(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    ledger: LedgerWriter | None = None,
) -> ProviderFactory:
    """Provider for a PDF path: configured model behind BudgetGuard (purpose EXTRACTION).

    Returns (None, reason) when the call must not happen (hosted without opt-in, bad endpoint).
    """

    def factory(pdf_path: Path) -> tuple[LlmProvider | None, str | None]:
        s = settings or get_settings()
        ids = _ids_from_path(pdf_path)
        project_id = ids[1] if ids else None
        try:
            inner = build_provider(model_config(s), s)
        except (LlmCallError, ValueError) as exc:
            return None, f"provider_unavailable: {exc}"
        sf = session_factory
        if sf is None:
            from qurylys.db.session import SessionLocal

            sf = SessionLocal
        if inner.is_hosted:
            if not s.hosted_llm_enabled:
                return None, "hosted_not_allowed: QURYLYS_HOSTED_LLM_ENABLED is off"
            allowed = False
            if project_id:
                with sf() as session:
                    project = session.get(Project, uuid.UUID(project_id))
                    allowed = bool(project and project.allow_hosted_llm)
            if not allowed:
                return None, "hosted_not_allowed: project.allow_hosted_llm is false"
        led = ledger
        if led is None:
            from qurylys.research.ledger import DbLedgerWriter

            led = DbLedgerWriter(sf)
        guard = BudgetGuard(
            inner,
            led,
            hosted_enabled=s.hosted_llm_enabled,
            budget_usd=s.hosted_llm_budget_usd,
            prices=s.llm_prices,
            purpose=CallPurpose.EXTRACTION,
            project_id=project_id,
        )
        return guard, None

    return factory
