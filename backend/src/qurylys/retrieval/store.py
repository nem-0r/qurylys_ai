"""Qdrant vector index (ADR-006): one collection per corpus, idempotent upserts, safe filters.

Isolation rule: every query against ``project_docs`` MUST carry a project_id; ``build_filter``
raises otherwise, so a cross-project search cannot be expressed through this module.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any, Literal, Protocol

from pydantic import BaseModel
from qdrant_client import QdrantClient, models

from qurylys.retrieval import bm25
from qurylys.retrieval.chunking import Chunk, Corpus, detect_language
from qurylys.retrieval.hybrid import RRF_K, rrf_fuse

_NAMESPACE = uuid.UUID("6f1c7a52-0b1e-4c7e-9a43-5d0f2f6c8e11")
_BATCH = 64
DENSE = "dense"  # named vectors: collection layout v2 (dense + sparse BM25)
SPARSE = "bm25"
Mode = Literal["dense", "sparse", "hybrid"]
# Set from the held-out evaluation, see README "Hybrid retrieval results".
DEFAULT_MODE: Mode = "hybrid"
PREFETCH = 50  # candidates taken from each ranker before fusion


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
        query_text: str | None = None,
        mode: Mode | None = None,
        index_version: str | None = None,
    ) -> list[SearchHit]: ...


class QdrantIndex:
    def __init__(
        self,
        client: QdrantClient | None = None,
        *,
        url: str = "http://localhost:6333",
        prefix: str = "",
        store_text: bool = True,
        avgdl: float = bm25.DEFAULT_AVGDL,
        lang_weights: dict[str, tuple[float, float]] | None = None,
        rrf_k: int = RRF_K,
    ) -> None:
        """store_text=False keeps text only in Postgres (ADR-006); norms have no DB, so True."""
        self._client = client or QdrantClient(url=url)
        self._prefix = prefix
        self._store_text = store_text
        self._avgdl = avgdl
        # OFF by default. {"kk": (dense_w, sparse_w)}: per-query-language RRF weights.
        self._lang_weights = lang_weights
        self._rrf_k = rrf_k

    def ensure_collection(self, corpus: Corpus, dim: int) -> None:
        name = collection_name(corpus, self._prefix)
        if self._client.collection_exists(name):
            return
        self._client.create_collection(
            name,
            vectors_config={DENSE: models.VectorParams(size=dim, distance=models.Distance.COSINE)},
            # IDF is applied by the server at query time (collection-wide statistics).
            sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
        )
        for field in ("project_id", "doc_id", "language", "index_version", "extraction_run_id"):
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
                    vector={
                        DENSE: list(vec),
                        SPARSE: self._sparse(bm25.encode_document(ch.text, avgdl=self._avgdl)),
                    },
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

    def delete_stale_for_document(
        self,
        corpus: Corpus,
        doc_id: str,
        *,
        keep_run_id: str,
        keep_version: str,
        project_id: str | None = None,
    ) -> None:
        """Delete the document's points that are not (keep_run_id, keep_version): replace-after-
        upsert, so the document never disappears from search while it is re-indexed."""
        base = build_filter(corpus, project_id=project_id, doc_ids=[doc_id])
        assert base is not None
        flt = models.Filter(
            must=base.must,
            must_not=[
                models.Filter(
                    must=[
                        models.FieldCondition(
                            key="extraction_run_id", match=models.MatchValue(value=keep_run_id)
                        ),
                        models.FieldCondition(
                            key="index_version", match=models.MatchValue(value=keep_version)
                        ),
                    ]
                )
            ],
        )
        self._client.delete(
            collection_name(corpus, self._prefix),
            points_selector=models.FilterSelector(filter=flt),
            wait=True,
        )

    def delete_other_versions(self, corpus: Corpus, keep_version: str) -> None:
        """GC: drop every point of ``corpus`` whose index_version is not ``keep_version``."""
        flt = models.Filter(
            must_not=[
                models.FieldCondition(
                    key="index_version", match=models.MatchValue(value=keep_version)
                )
            ]
        )
        self._client.delete(
            collection_name(corpus, self._prefix),
            points_selector=models.FilterSelector(filter=flt),
            wait=True,
        )

    def count(
        self,
        corpus: Corpus,
        *,
        doc_id: str | None = None,
        project_id: str | None = None,
        index_version: str | None = None,
        extraction_run_id: str | None = None,
    ) -> int:
        must: list[models.Condition] = [
            models.FieldCondition(key=key, match=models.MatchValue(value=value))
            for key, value in (
                ("doc_id", doc_id),
                ("project_id", project_id),
                ("index_version", index_version),
                ("extraction_run_id", extraction_run_id),
            )
            if value is not None
        ]
        flt = models.Filter(must=must) if must else None
        return self._client.count(
            collection_name(corpus, self._prefix), count_filter=flt, exact=True
        ).count

    @staticmethod
    def _sparse(enc: tuple[list[int], list[float]]) -> models.SparseVector:
        return models.SparseVector(indices=enc[0], values=enc[1])

    def search(
        self,
        corpus: Corpus,
        vector: Sequence[float],
        *,
        limit: int = 5,
        project_id: str | None = None,
        doc_ids: Sequence[str] | None = None,
        languages: Sequence[str] | None = None,
        query_text: str | None = None,
        mode: Mode | None = None,
        index_version: str | None = None,
    ) -> list[SearchHit]:
        """dense | sparse (BM25) | hybrid (RRF of both). The same filter, built once by
        ``build_filter`` (project boundary mandatory for project_docs), is applied to every
        sub-query, so fusion can never widen the scope."""
        if mode is None:
            # default mode; a caller that passes only a vector keeps working (dense)
            mode = DEFAULT_MODE if query_text else "dense"
        flt = build_filter(
            corpus,
            project_id=project_id,
            doc_ids=doc_ids,
            languages=languages,
            index_version=index_version,
        )
        name = collection_name(corpus, self._prefix)
        if mode != "dense" and not query_text:
            raise ValueError(f"mode={mode!r} needs query_text")
        depth = limit if mode != "hybrid" else max(limit, PREFETCH)

        def run(query: Any, using: str) -> list[SearchHit]:
            res = self._client.query_points(
                name,
                query=query,
                using=using,
                query_filter=flt,
                limit=depth,
                with_payload=True,
            )
            return [SearchHit(id=str(p.id), score=p.score, **(p.payload or {})) for p in res.points]

        dense = run(list(vector), DENSE) if mode in ("dense", "hybrid") else []
        sparse: list[SearchHit] = []
        if mode in ("sparse", "hybrid"):
            assert query_text is not None
            sparse = run(self._sparse(bm25.encode_query(query_text)), SPARSE)
        if mode == "dense":
            return dense[:limit]
        if mode == "sparse":
            return sparse[:limit]
        weights = None
        if self._lang_weights:
            weights = self._lang_weights.get(detect_language(query_text or ""))
        by_id = {h.id: h for h in [*sparse, *dense]}
        fused = rrf_fuse(
            [[h.id for h in dense], [h.id for h in sparse]], k=self._rrf_k, weights=weights
        )
        return [by_id[i].model_copy(update={"score": s}) for i, s in fused[:limit]]
