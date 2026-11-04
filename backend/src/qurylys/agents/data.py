"""Read-only, project-bound data access used by tools.

The project id is fixed when the object is built (server side). Methods never accept a
project id, so a tool cannot be pointed at another project.
"""

from __future__ import annotations

import uuid
from typing import Literal, Protocol

from pydantic import BaseModel
from qdrant_client.http.exceptions import UnexpectedResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from qurylys.db.models import (
    Document,
    ExtractedField,
    FieldEvidence,
    FieldReview,
    ProcessingJob,
)
from qurylys.documents import review as review_service
from qurylys.retrieval.chunking import Corpus
from qurylys.retrieval.embedder import Embedder
from qurylys.retrieval.indexing import current_index_version
from qurylys.retrieval.store import QdrantIndex, SearchHit


class RetrievalError(Exception):
    def __init__(self, kind: Literal["not_indexed", "unavailable"], message: str) -> None:
        super().__init__(message)
        self.kind = kind


class DocumentMeta(BaseModel):
    document_id: str
    filename: str
    doc_type: str
    language: str
    page_count: int | None
    status: str
    created_at: str


class EvidenceView(BaseModel):
    page_no: int
    bbox: list[float]
    text_span: str | None
    source: str


class FieldView(BaseModel):
    field_name: str
    value_type: str
    current_value: str | None
    raw_value: str | None
    review_status: str  # unreviewed | approve | correct | reject
    method: str
    evidence_status: str
    evidence: list[EvidenceView]


class AgentData(Protocol):
    def get_document(self, document_id: str) -> DocumentMeta | None:
        """None when absent OR belonging to another project (indistinguishable)."""
        ...

    def get_fields(self, document_id: str) -> list[FieldView]: ...

    def search_project_docs(self, query: str, k: int) -> list[SearchHit]: ...

    def search_norms(self, query: str, k: int) -> list[SearchHit]: ...


def _as_uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return None


class SqlAgentData:
    def __init__(
        self,
        session: Session,
        project_id: uuid.UUID,
        *,
        index: QdrantIndex | None,
        embedder: Embedder | None,
    ) -> None:
        self._s = session
        self._project_id = project_id
        self._index = index
        self._embedder = embedder

    def get_document(self, document_id: str) -> DocumentMeta | None:
        doc_uuid = _as_uuid(document_id)
        if doc_uuid is None:
            return None
        d = self._s.scalar(
            select(Document).where(Document.id == doc_uuid, Document.project_id == self._project_id)
        )
        if d is None:
            return None
        return DocumentMeta(
            document_id=str(d.id),
            filename=d.filename_original,
            doc_type=d.doc_type,
            language=d.language,
            page_count=d.page_count,
            status=d.status,
            created_at=d.created_at.isoformat(),
        )

    def get_fields(self, document_id: str) -> list[FieldView]:
        doc_uuid = _as_uuid(document_id)
        if doc_uuid is None or self.get_document(document_id) is None:
            return []
        run_id = self._s.scalar(
            select(ProcessingJob.current_run_id)
            .where(ProcessingJob.document_id == doc_uuid, ProcessingJob.current_run_id.is_not(None))
            .order_by(ProcessingJob.created_at.desc(), ProcessingJob.id.desc())
            .limit(1)
        )
        if run_id is None:
            return []
        fields = list(
            self._s.scalars(
                select(ExtractedField)
                .where(ExtractedField.extraction_run_id == run_id)
                .options(selectinload(ExtractedField.evidence).selectinload(FieldEvidence.page))
                .order_by(ExtractedField.field_name)
            )
        )
        out: list[FieldView] = []
        for f in fields:
            latest: FieldReview | None = review_service.latest_review(
                self._s, doc_uuid, f.field_name
            )
            current = review_service.effective_value(f, latest)
            out.append(
                FieldView(
                    field_name=f.field_name,
                    value_type=f.value_type,
                    current_value=review_service.present(f.value_type, current),
                    raw_value=f.raw_value,
                    review_status=latest.action if latest else "unreviewed",
                    method=f.method,
                    evidence_status=f.evidence_status,
                    evidence=[
                        EvidenceView(
                            page_no=e.page.page_no,
                            bbox=[float(x) for x in e.bbox],
                            text_span=e.text_span,
                            source=e.source,
                        )
                        for e in f.evidence
                    ],
                )
            )
        return out

    def _search(self, corpus: Corpus, query: str, k: int) -> list[SearchHit]:
        if self._index is None or self._embedder is None:
            raise RetrievalError("unavailable", "retrieval is not configured")
        try:
            vector = self._embedder.embed_query(query)
            if corpus is Corpus.PROJECT_DOCS:
                # build_filter makes project_id mandatory; the filter is server-side only.
                hits = self._index.search(
                    corpus,
                    vector,
                    limit=k,
                    project_id=str(self._project_id),
                    query_text=query,
                    index_version=current_index_version(),
                )
                # defense in depth: drop anything that is not ours
                return [h for h in hits if h.project_id == str(self._project_id)]
            # query_text enables the default hybrid (dense + BM25, RRF) retrieval mode.
            return self._index.search(corpus, vector, limit=k, query_text=query)
        except UnexpectedResponse as e:
            if e.status_code == 404:
                raise RetrievalError("not_indexed", f"collection {corpus.value} missing") from e
            raise RetrievalError("unavailable", f"vector store error {e.status_code}") from e
        except RetrievalError:
            raise
        except Exception as e:  # connection refused, embedder failure, ...
            raise RetrievalError("unavailable", f"{type(e).__name__}") from e

    def search_project_docs(self, query: str, k: int) -> list[SearchHit]:
        return self._search(Corpus.PROJECT_DOCS, query, k)

    def search_norms(self, query: str, k: int) -> list[SearchHit]:
        return self._search(Corpus.NORMS, query, k)
