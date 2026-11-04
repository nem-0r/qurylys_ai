"""Indexing of uploaded project documents into the ``project_docs`` Qdrant corpus.

Flow (Celery task ``qurylys.index_document``, enqueued after a processing job reaches
COMPLETED / PARTIALLY_COMPLETED; E5 therefore never runs inside the isolated pipeline child):

    page texts (isolated re-extraction, OCR only when the document has scanned pages)
      -> chunk_plain_pages (+ project_id, doc_id, page_no, language, index_version, run id)
      -> E5 dense + BM25 sparse -> idempotent upsert (deterministic point ids)
      -> delete the document's points of any other run/version (replace-after-upsert)
      -> document.index_* columns

Deviation from "delete old points first": the old points are removed AFTER the new ones are
written, so a reprocess never leaves the document un-searchable, and a failed re-index keeps the
previous (still valid) index. Point ids are (doc, chunk, index_version), so the same chunk is
overwritten; leftovers from a longer previous run are removed by ``delete_stale_for_document``.

Search must filter ``current_index_version()``; ``gc_old_versions`` drops everything else.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import structlog
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from qurylys.core.config import get_settings
from qurylys.db.models import Document, DocumentPage, ExtractionRun
from qurylys.retrieval.chunking import Chunk, Corpus, chunk_plain_pages
from qurylys.retrieval.embedder import E5_DIM, E5_REVISION, E5Embedder, Embedder
from qurylys.retrieval.store import QdrantIndex
from qurylys.storage import Storage

log = structlog.get_logger()

SessionFactory = Callable[[], Session]
TextSource = Callable[[Path, bool], Sequence[tuple[int, str]]]


class IndexSettings(BaseSettings):
    """QURYLYS_INDEX_*; Qdrant URL falls back to QURYLYS_CHAT_QDRANT_URL (same server)."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="QURYLYS_INDEX_", extra="ignore")

    enabled: bool = True  # enqueue index_document after processing
    project_index_version: str = "pd1"  # bump to re-chunk/re-embed; sweeper re-indexes lazily
    qdrant_url: str = Field(
        default="http://localhost:6333",
        validation_alias=AliasChoices("QURYLYS_INDEX_QDRANT_URL", "QURYLYS_CHAT_QDRANT_URL"),
    )
    e5_revision: str = E5_REVISION  # pinned HF commit of multilingual-e5-small
    warm_embedder: bool = True  # API lifespan warms E5 only if chat is also configured
    sweep_grace_s: int = Field(default=120, ge=0)
    sweep_batch: int = Field(default=50, ge=1)


@lru_cache
def get_index_settings() -> IndexSettings:
    return IndexSettings()


def current_index_version() -> str:
    return get_index_settings().project_index_version


_index: QdrantIndex | None = None
_embedder: Embedder | None = None


def get_index() -> QdrantIndex:
    return _index or _default_index(get_index_settings().qdrant_url)


@lru_cache
def _default_index(url: str) -> QdrantIndex:
    return QdrantIndex(url=url)


def get_embedder() -> Embedder:
    return _embedder or _default_embedder(get_index_settings().e5_revision)


@lru_cache
def _default_embedder(revision: str) -> E5Embedder:
    return E5Embedder(revision=revision)


def set_backends(index: QdrantIndex | None, embedder: Embedder | None) -> None:
    """Tests inject a prefixed index / HashingEmbedder; ``None`` restores the defaults."""
    global _index, _embedder
    _index, _embedder = index, embedder


def ensure_project_docs_collection(index: QdrantIndex, dim: int = E5_DIM) -> None:
    index.ensure_collection(Corpus.PROJECT_DOCS, dim)


def default_text_source(path: Path, ocr: bool) -> Sequence[tuple[int, str]]:
    s = get_settings()
    if not s.pipeline_isolation:
        from qurylys.retrieval.page_text import pdf_page_texts

        return pdf_page_texts(path, ocr=ocr)
    from qurylys.jobs.isolation import run_isolated

    out = run_isolated(
        "page_texts",
        path,
        memory_mb=s.pipeline_memory_limit_mb,
        cpu_s=s.pipeline_cpu_limit_s,
        wall_timeout_s=s.pipeline_wall_timeout_s,
        methods=("ocr",) if ocr else ("rule",),
    )
    return list(out)


def build_chunks(
    pages: Sequence[tuple[int, str]],
    *,
    project_id: uuid.UUID | str,
    document_id: uuid.UUID | str,
    title: str,
    run_id: uuid.UUID | str,
    index_version: str,
) -> list[Chunk]:
    """Pure: plain-page chunks carrying everything a citation / filter needs.

    ``bbox`` stays None: chunks are character windows over a page, not layout blocks."""
    return chunk_plain_pages(
        pages,
        corpus=Corpus.PROJECT_DOCS,
        doc_id=str(document_id),
        title=title,
        project_id=str(project_id),
        index_version=index_version,
        extraction_run_id=str(run_id),
    )


def latest_run_id(session: Session, document_id: uuid.UUID) -> uuid.UUID | None:
    return session.scalar(
        select(ExtractionRun.id)
        .where(ExtractionRun.document_id == document_id)
        .order_by(ExtractionRun.created_at.desc(), ExtractionRun.id.desc())
        .limit(1)
    )


@dataclass(frozen=True)
class IndexResult:
    status: str  # indexed | superseded | missing
    chunks: int = 0
    embed_s: float = 0.0
    total_s: float = 0.0


def _set_state(session_factory: SessionFactory, document_id: uuid.UUID, **values: object) -> None:
    with session_factory() as s:
        doc = s.get(Document, document_id)
        if doc is not None:
            for k, v in values.items():
                setattr(doc, k, v)
            s.commit()


def index_document(
    document_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    session_factory: SessionFactory,
    storage: Storage,
    index: QdrantIndex,
    embedder: Embedder,
    text_source: TextSource = default_text_source,
) -> IndexResult:
    """Index one document run. Idempotent; safe to call any number of times."""
    t0 = time.perf_counter()
    with session_factory() as s:
        doc = s.get(Document, document_id)
        if doc is None:
            return IndexResult("missing")
        if latest_run_id(s, document_id) != run_id:
            return IndexResult("superseded")  # a newer run owns the index
        project_id, title, key = doc.project_id, doc.filename_original, doc.storage_key
        needs_ocr = bool(
            s.scalar(
                select(DocumentPage.id)
                .where(DocumentPage.document_id == document_id, DocumentPage.is_probably_scanned)
                .limit(1)
            )
        )
        version = current_index_version()
        doc.index_status = "pending"
        doc.index_error = None
        s.commit()

    try:
        pages = text_source(storage.local_path("originals", key), needs_ocr)
        chunks = build_chunks(
            pages,
            project_id=project_id,
            document_id=document_id,
            title=title,
            run_id=run_id,
            index_version=version,
        )
        t1 = time.perf_counter()
        vectors = embedder.embed_documents([c.text for c in chunks]) if chunks else []
        embed_s = time.perf_counter() - t1
        ensure_project_docs_collection(index, embedder.dim)
        with session_factory() as s:
            # Row lock: serialises concurrent index tasks of one document and the final check.
            doc = s.execute(
                select(Document).where(Document.id == document_id).with_for_update()
            ).scalar_one_or_none()
            if doc is None:
                return IndexResult("missing")
            if latest_run_id(s, document_id) != run_id:
                return IndexResult("superseded")
            if chunks:
                index.upsert(chunks, vectors)
            index.delete_stale_for_document(
                Corpus.PROJECT_DOCS,
                str(document_id),
                keep_run_id=str(run_id),
                keep_version=version,
                project_id=str(project_id),
            )
            doc.index_status = "indexed"
            doc.index_version = version
            doc.indexed_run_id = run_id
            doc.indexed_chunk_count = len(chunks)
            doc.indexed_at = datetime.now(UTC)
            doc.index_error = None
            s.commit()
    except Exception as exc:
        # Type name only: exception text may embed document text / SQL parameters.
        _set_state(
            session_factory, document_id, index_status="failed", index_error=type(exc).__name__
        )
        log.error("index.failed", document_id=str(document_id), exc_type=type(exc).__name__)
        raise
    total = time.perf_counter() - t0
    log.info(
        "index.done", document_id=str(document_id), chunks=len(chunks), embed_s=round(embed_s, 2)
    )
    return IndexResult("indexed", len(chunks), embed_s, total)


def remove_document_index(
    document_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    index: QdrantIndex,
    session_factory: SessionFactory | None = None,
) -> None:
    """Remove every point of a document (call when a document is deleted). Also resets the state
    when the row still exists."""
    index.delete_document(Corpus.PROJECT_DOCS, str(document_id), project_id=str(project_id))
    if session_factory is not None:
        _set_state(
            session_factory,
            document_id,
            index_status="not_indexed",
            index_version=None,
            indexed_run_id=None,
            indexed_chunk_count=None,
            indexed_at=None,
            index_error=None,
        )


def gc_old_versions(index: QdrantIndex, keep_version: str | None = None) -> None:
    """Delete project_docs points of every index_version except the current one."""
    index.delete_other_versions(Corpus.PROJECT_DOCS, keep_version or current_index_version())


def find_unindexed(session_factory: SessionFactory) -> list[tuple[uuid.UUID, uuid.UUID]]:
    """(document_id, latest_run_id) of processed documents whose index is missing, stale (older
    index_version) or stuck in ``pending`` for longer than the grace period. ``failed`` documents
    are not retried blindly (that would loop on a permanent error)."""
    cfg = get_index_settings()
    cutoff = datetime.now(UTC) - timedelta(seconds=cfg.sweep_grace_s)
    out: list[tuple[uuid.UUID, uuid.UUID]] = []
    with session_factory() as s:
        docs = s.scalars(
            select(Document)
            .where(
                Document.status == "PROCESSED",
                Document.updated_at < cutoff,
                Document.index_status.in_(("not_indexed", "pending"))
                | (Document.index_version.is_distinct_from(cfg.project_index_version)),
            )
            .order_by(Document.updated_at)
            .limit(cfg.sweep_batch)
        )
        for d in docs:
            run = latest_run_id(s, d.id)
            if run is not None:
                out.append((d.id, run))
    return out


def sweep_unindexed(
    session_factory: SessionFactory, enqueue: Callable[[uuid.UUID, uuid.UUID], None]
) -> int:
    """Re-enqueue lost / outdated index work. Returns the number enqueued."""
    n = 0
    for doc_id, run_id in find_unindexed(session_factory):
        try:
            enqueue(doc_id, run_id)
            n += 1
        except Exception as exc:
            log.error("index.sweep_enqueue_failed", document_id=str(doc_id), error=str(exc))
    return n
