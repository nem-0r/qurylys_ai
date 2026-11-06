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
from typing import Any

import structlog
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from qdrant_client.http.exceptions import UnexpectedResponse
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from qurylys.core.config import get_settings
from qurylys.db.dispatch import claim_dispatch, release_dispatch
from qurylys.db.models import Document, DocumentPage, ExtractionRun
from qurylys.jobs.isolation import ChildException, IsolationError
from qurylys.retrieval.chunking import Chunk, Corpus, chunk_plain_pages
from qurylys.retrieval.embedder import E5_DIM, E5_REVISION, E5Embedder, Embedder
from qurylys.retrieval.page_text import PageTextResult, safe_reason
from qurylys.retrieval.store import QdrantIndex
from qurylys.storage import Storage

log = structlog.get_logger()

SessionFactory = Callable[[], Session]
TextSource = Callable[[Path, bool], Sequence[tuple[int, str]] | PageTextResult]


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
    dispatch_lease_s: int = Field(default=600, ge=1)
    sweep_batch: int = Field(default=50, ge=1)
    verify_batch: int = Field(default=20, ge=0)  # indexed docs whose Qdrant count is sampled/sweep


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


def default_text_source(path: Path, ocr: bool) -> PageTextResult:
    s = get_settings()
    if not s.pipeline_isolation:
        from qurylys.retrieval.page_text import pdf_page_texts_covered

        return pdf_page_texts_covered(path, ocr=ocr)
    from qurylys.jobs.isolation import run_isolated

    out = run_isolated(
        "page_texts",
        path,
        memory_mb=s.pipeline_memory_limit_mb,
        cpu_s=s.pipeline_cpu_limit_s,
        wall_timeout_s=s.pipeline_wall_timeout_s,
        methods=("ocr",) if ocr else ("rule",),
    )
    return PageTextResult.from_wire(out)


def safe_error_code(exc: BaseException) -> str:
    """Class name plus a stable reason code; never ``str(exc)`` (may embed document text / SQL
    parameters). E.g. ``IsolationError:memory``, ``ChildException:TextExtractionIncomplete:
    text_incomplete:inspect``."""
    name = type(exc).__name__
    kind = getattr(exc, "kind", None)  # IsolationError: timeout | cpu | memory | crashed | ...
    if isinstance(exc, ChildException):
        parts = [exc.reason]
        name = f"{name}:{exc.error_type}"  # both already validated identifiers
    elif isinstance(exc, IsolationError):
        parts = [kind if isinstance(kind, str) else None]
    else:
        parts = [getattr(exc, "reason", None)]
    tail = ":".join(r for r in (safe_reason(p) for p in parts) if r)
    return f"{name}:{tail}"[:200] if tail else name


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
    coverage_note: str | None = None  # "partial:<reason>:<done>/<total>" for a bounded prefix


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
        version = current_index_version()
        if (
            doc.index_status == "indexed"
            and doc.index_version == version
            and doc.indexed_run_id == run_id
            and doc.indexed_chunk_count is not None
        ):
            try:
                found = index.count(
                    Corpus.PROJECT_DOCS,
                    doc_id=str(document_id),
                    project_id=str(project_id),
                    index_version=version,
                    extraction_run_id=str(run_id),
                )
            except UnexpectedResponse as exc:
                if exc.status_code != 404:
                    raise
            else:
                if found == doc.indexed_chunk_count:
                    return IndexResult("indexed", found, total_s=time.perf_counter() - t0)
        needs_ocr = bool(
            s.scalar(
                select(DocumentPage.id)
                .where(DocumentPage.document_id == document_id, DocumentPage.is_probably_scanned)
                .limit(1)
            )
        )
        doc.index_status = "pending"
        doc.index_error = None
        s.commit()

    try:
        source = text_source(storage.local_path("originals", key), needs_ocr)
        pages = source.pages if isinstance(source, PageTextResult) else source
        coverage_note = source.coverage_note() if isinstance(source, PageTextResult) else None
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
            # Bounded prefix: still "indexed" (UI contract unchanged) but never silent: the
            # structured note lives in index_error, which is document-text-free by construction.
            doc.index_error = coverage_note
            s.commit()
    except Exception as exc:
        # Class + stable reason code only: exception text may embed document text / SQL params.
        code = safe_error_code(exc)
        _set_state(session_factory, document_id, index_status="failed", index_error=code)
        log.error("index.failed", document_id=str(document_id), exc_type=type(exc).__name__,
                  error_code=code)  # fmt: skip
        raise
    total = time.perf_counter() - t0
    log.info(
        "index.done",
        document_id=str(document_id),
        chunks=len(chunks),
        embed_s=round(embed_s, 2),
        coverage=coverage_note or "complete",
    )
    if coverage_note:
        log.warning("index.partial", document_id=str(document_id), coverage=coverage_note)
    return IndexResult("indexed", len(chunks), embed_s, total, coverage_note)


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


def _latest_run_subquery() -> Any:
    return (
        select(ExtractionRun.id)
        .where(ExtractionRun.document_id == Document.id)
        .order_by(ExtractionRun.created_at.desc(), ExtractionRun.id.desc())
        .limit(1)
        .correlate(Document)
        .scalar_subquery()
    )


def find_unindexed(session_factory: SessionFactory) -> list[tuple[uuid.UUID, uuid.UUID]]:
    """(document_id, latest_run_id) of processed documents whose index is missing, stale or stuck.

    Selected: ``not_indexed`` / ``pending`` past the grace period; an ``index_version`` other
    than the current one; and ``indexed`` documents whose ``indexed_run_id`` is not the latest
    extraction run (a reprocess whose enqueue was lost). ``failed`` documents are not retried
    blindly, including on version mismatch (that would loop on a permanent error).
    Explicit reprocessing/rebuild can request another attempt."""
    cfg = get_index_settings()
    cutoff = datetime.now(UTC) - timedelta(seconds=cfg.sweep_grace_s)
    out: list[tuple[uuid.UUID, uuid.UUID]] = []
    with session_factory() as s:
        docs = s.scalars(
            select(Document)
            .where(
                Document.status == "PROCESSED",
                Document.updated_at < cutoff,
                # A fresh task resets Celery's retry counter. Version mismatch
                # must not bypass the failed-state policy and retry forever.
                Document.index_status != "failed",
                Document.index_status.in_(("not_indexed", "pending"))
                | (Document.index_version.is_distinct_from(cfg.project_index_version))
                | (
                    (Document.index_status == "indexed")
                    & Document.indexed_run_id.is_distinct_from(_latest_run_subquery())
                ),
            )
            .order_by(Document.updated_at)
            .limit(cfg.sweep_batch)
        )
        for d in docs:
            run = latest_run_id(s, d.id)
            if run is not None:
                out.append((d.id, run))
    return out


def _missing_in_index(
    session_factory: SessionFactory, index: QdrantIndex
) -> list[tuple[uuid.UUID, uuid.UUID]]:
    """Randomly sampled `indexed` documents whose Qdrant point count differs from the recorded
    chunk count (points lost, or the collection was wiped / restored empty). They are reset to
    ``pending`` so the normal grace/enqueue path re-indexes them. If Qdrant is unreachable
    nothing is reset (an outage must not trigger a mass re-index)."""
    cfg = get_index_settings()
    cutoff = datetime.now(UTC) - timedelta(seconds=cfg.sweep_grace_s)
    lost: list[tuple[uuid.UUID, uuid.UUID]] = []
    with session_factory() as s:
        sample = s.execute(
            select(
                Document.id,
                Document.indexed_chunk_count,
                Document.project_id,
                Document.index_version,
                Document.indexed_run_id,
            )
            .where(
                Document.status == "PROCESSED",
                Document.index_status == "indexed",
                Document.index_version == cfg.project_index_version,
                Document.updated_at < cutoff,
            )
            .order_by(func.random())
            .limit(cfg.verify_batch)
        ).all()
        runs = {row.id: latest_run_id(s, row.id) for row in sample}
    for doc_id, expected, project_id, version, generation in sample:
        try:
            found = index.count(
                Corpus.PROJECT_DOCS,
                doc_id=str(doc_id),
                project_id=str(project_id),
                index_version=version,
                extraction_run_id=str(generation) if generation else None,
            )
        except UnexpectedResponse as exc:
            if exc.status_code != 404:  # 404 = collection is gone
                log.warning("index.verify_unavailable", status=exc.status_code)
                return lost
            found = 0
        except Exception as exc:
            log.warning("index.verify_unavailable", exc_type=type(exc).__name__)
            return lost
        run = runs[doc_id]
        if found != (expected or 0) and run is not None:
            log.warning("index.lost_points", document_id=str(doc_id), found=found)
            # Do not overwrite a concurrent completion using this old snapshot.
            with session_factory() as session, session.begin():
                changed = session.scalar(
                    update(Document)
                    .where(
                        Document.id == doc_id,
                        Document.index_status == "indexed",
                        Document.index_version.is_not_distinct_from(version),
                        Document.indexed_run_id.is_not_distinct_from(generation),
                        Document.indexed_chunk_count.is_not_distinct_from(expected),
                    )
                    .values(index_status="pending")
                    .returning(Document.id)
                )
            if changed is not None:
                lost.append((doc_id, run))
    return lost


def sweep_unindexed(
    session_factory: SessionFactory,
    enqueue: Callable[[uuid.UUID, uuid.UUID], None],
    *,
    index: QdrantIndex | None = None,
    verify: bool = True,
) -> int:
    """Re-enqueue lost / outdated / vanished index work. Returns the number enqueued."""
    todo = find_unindexed(session_factory)
    if verify:
        try:
            todo += _missing_in_index(session_factory, index or get_index())
        except Exception as exc:  # verification is best effort; never block the sweep
            log.warning("index.verify_failed", exc_type=type(exc).__name__)
    n = 0
    for doc_id, run_id in dict.fromkeys(todo):
        token = claim_dispatch(
            session_factory,
            "index",
            run_id,
            lease_s=get_index_settings().dispatch_lease_s,
        )
        if token is None:
            continue
        try:
            enqueue(doc_id, run_id)
            n += 1
        except Exception as exc:
            release_dispatch(session_factory, "index", run_id, token)
            log.error("index.sweep_enqueue_failed", document_id=str(doc_id), error=str(exc))
    return n


def rebuild_all(
    session_factory: SessionFactory,
    enqueue: Callable[[uuid.UUID, uuid.UUID], None],
    *,
    project_id: uuid.UUID | None = None,
) -> int:
    """Operator rebuild of the whole index from the originals (e.g. after Qdrant data loss):
    resets every processed document to ``not_indexed`` and enqueues its latest run."""
    with session_factory() as s:
        stmt = select(Document.id).where(Document.status == "PROCESSED")
        if project_id is not None:
            stmt = stmt.where(Document.project_id == project_id)
        ids = list(s.scalars(stmt))
        todo = [(d, r) for d in ids if (r := latest_run_id(s, d)) is not None]
    n = 0
    for doc_id, run_id in todo:
        _set_state(session_factory, doc_id, index_status="not_indexed", index_error=None)
        try:
            enqueue(doc_id, run_id)
            n += 1
        except Exception as exc:
            log.error("index.rebuild_enqueue_failed", document_id=str(doc_id), error=str(exc))
    return n
