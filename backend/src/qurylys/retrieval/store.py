"""Qdrant vector index (ADR-006): one collection per corpus, idempotent upserts, safe filters.

Isolation rule: every query against ``project_docs`` MUST carry a project_id; ``build_filter``
raises otherwise, so a cross-project search cannot be expressed through this module.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any, Protocol

from pydantic import BaseModel
from qdrant_client import QdrantClient, models

from qurylys.retrieval.chunking import Chunk, Corpus

_NAMESPACE = uuid.UUID("6f1c7a52-0b1e-4c7e-9a43-5d0f2f6c8e11")
_BATCH = 64


def point_id(doc_id: str, chunk_id: str, index_version: str) -> str:
    """Deterministic UUIDv5 -> re-indexing the same chunk overwrites the same point."""
    return str(uuid.uuid5(_NAMESPACE, f"{doc_id}\x1f{chunk_id}\x1f{index_version}"))


def collection_name(corpus: Corpus, prefix: str = "") -> str:
    return f"{prefix}{corpus.value}"


def build_filter(
    corpus: Corpus,
    *,
    project_id: str | None = None,
    doc_ids: Sequence[str] | None = None,
    languages: Sequence[str] | None = None,
    index_version: str | None = None,
) -> models.Filter | None:
    """Build a Qdrant filter. project_docs requires project_id; norms forbids it."""
    must: list[models.Condition] = []
    if corpus is Corpus.PROJECT_DOCS:
        if not project_id:
            raise ValueError("project_id is mandatory when searching project_docs")
        must.append(
            models.FieldCondition(key="project_id", match=models.MatchValue(value=project_id))
        )
    elif project_id:
        raise ValueError("norms is a global corpus; project_id must not be set")
    if doc_ids:
        must.append(models.FieldCondition(key="doc_id", match=models.MatchAny(any=list(doc_ids))))
    if languages:
        must.append(
            models.FieldCondition(key="language", match=models.MatchAny(any=list(languages)))
        )
    if index_version:
        must.append(
            models.FieldCondition(key="index_version", match=models.MatchValue(value=index_version))
        )
    return models.Filter(must=must) if must else None


class SearchHit(BaseModel):
    id: str
    score: float
    doc_id: str
    chunk_id: str
    title: str
    text: str | None = None
    clause_id: str | None = None
    page_no: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    language: str = "und"
    project_id: str | None = None


class VectorIndex(Protocol):
    """Interface hiding the store, so a pgvector adapter can be compared on the same eval."""

    def ensure_collection(self, corpus: Corpus, dim: int) -> None: ...

    def upsert(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> int: ...

    def search(
        self,
        corpus: Corpus,
        vector: Sequence[float],
        *,
        limit: int = 5,
        project_id: str | None = None,
        doc_ids: Sequence[str] | None = None,
        languages: Sequence[str] | None = None,
    ) -> list[SearchHit]: ...


class QdrantIndex:
    def __init__(
        self,
        client: QdrantClient | None = None,
        *,
        url: str = "http://localhost:6333",
        prefix: str = "",
        store_text: bool = True,
    ) -> None:
        """store_text=False keeps text only in Postgres (ADR-006); norms have no DB, so True."""
        self._client = client or QdrantClient(url=url)
        self._prefix = prefix
        self._store_text = store_text

    def ensure_collection(self, corpus: Corpus, dim: int) -> None:
        name = collection_name(corpus, self._prefix)
        if self._client.collection_exists(name):
            return
        self._client.create_collection(
            name,
            vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE),
        )
        # HYBRID HOOK: add sparse_vectors_config (BM25/SPLADE) here and a fused query in
        # search() only if the retrieval eval shows benefit (ADR-006).
        for field in ("project_id", "doc_id", "language", "index_version"):
            self._client.create_payload_index(
                name, field_name=field, field_schema=models.PayloadSchemaType.KEYWORD
            )

    def drop_collection(self, corpus: Corpus) -> None:
        self._client.delete_collection(collection_name(corpus, self._prefix))

    def upsert(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> int:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have equal length")
        by_corpus: dict[Corpus, list[models.PointStruct]] = {}
        for ch, vec in zip(chunks, vectors, strict=True):
            payload: dict[str, Any] = ch.model_dump(mode="json", exclude={"text"})
            if self._store_text:
                payload["text"] = ch.text
            by_corpus.setdefault(ch.corpus, []).append(
                models.PointStruct(
                    id=point_id(ch.doc_id, ch.chunk_id, ch.index_version),
                    vector=list(vec),
                    payload=payload,
                )
            )
        for corpus, points in by_corpus.items():
            name = collection_name(corpus, self._prefix)
            for i in range(0, len(points), _BATCH):
                self._client.upsert(name, points=points[i : i + _BATCH], wait=True)
        return len(chunks)

    def delete_document(
        self, corpus: Corpus, doc_id: str, *, project_id: str | None = None
    ) -> None:
        flt = build_filter(corpus, project_id=project_id, doc_ids=[doc_id])
        assert flt is not None
        self._client.delete(
            collection_name(corpus, self._prefix),
            points_selector=models.FilterSelector(filter=flt),
            wait=True,
        )

    def count(self, corpus: Corpus) -> int:
        return self._client.count(collection_name(corpus, self._prefix), exact=True).count

    def search(
        self,
        corpus: Corpus,
        vector: Sequence[float],
        *,
        limit: int = 5,
        project_id: str | None = None,
        doc_ids: Sequence[str] | None = None,
        languages: Sequence[str] | None = None,
    ) -> list[SearchHit]:
        flt = build_filter(corpus, project_id=project_id, doc_ids=doc_ids, languages=languages)
        res = self._client.query_points(
            collection_name(corpus, self._prefix),
            query=list(vector),
            query_filter=flt,
            limit=limit,
            with_payload=True,
        )
        return [SearchHit(id=str(p.id), score=p.score, **(p.payload or {})) for p in res.points]
