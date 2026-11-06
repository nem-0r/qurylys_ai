"""Read-only, project-bound data access used by tools.

The project id is fixed when the object is built (server side). Methods never accept a
project id, so a tool cannot be pointed at another project.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Literal, Protocol

from pydantic import BaseModel
from qdrant_client.http.exceptions import UnexpectedResponse
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, selectinload

from qurylys.db.models import (
    Document,
    ExtractedField,
    FieldEvidence,
    FieldReview,
    ProcessingJob,
    ValidationFinding,
)
from qurylys.documents import review as review_service
from qurylys.retrieval.chunking import Corpus
from qurylys.retrieval.embedder import Embedder
from qurylys.retrieval.indexing import current_index_version
from qurylys.retrieval.store import QdrantIndex, SearchHit
from qurylys.validation import service as validation_service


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
    current_value: str | None  # the REVIEWED value (after human corrections) - the answer
    raw_value: str | None  # original text as printed in the document
    extracted_value: str | None = None  # original normalized extraction (before any review)
    corrected_by_reviewer: bool = False
    review_status: str  # unreviewed | approve | correct | reject
    method: str
    evidence_status: str
    evidence: list[EvidenceView]


class FindingView(BaseModel):
    finding_id: str
    category: str
    severity: str
    rule_id: str
    status: str
    explanation: str
    document_id: str | None
    expected: str | None
    actual: str | None
    affected_fields: list[str]


class FindingsView(BaseModel):
    """One page of the project's latest validation run + whole-run summary."""

    validated: bool  # False: validation was never run for the project
    run_id: str | None = None
    run_status: str | None = None
    total: int = 0
    offset: int = 0
    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    items: list[FindingView] = []


class AgentData(Protocol):
    def get_document(self, document_id: str) -> DocumentMeta | None:
        """None when absent OR belonging to another project (indistinguishable)."""
        ...

    def get_fields(self, document_id: str) -> list[FieldView]: ...

    def search_project_docs(self, query: str, k: int) -> list[SearchHit]: ...

    def search_norms(self, query: str, k: int) -> list[SearchHit]: ...

    def list_findings(
        self,
        *,
        status: str | None = None,
        severity: str | None = None,
        category: str | None = None,
        offset: int = 0,
        limit: int = 10,
    ) -> FindingsView:
        """Findings of the bound project's latest validation run (paginated, filtered)."""
        ...


def _as_uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return None


class SqlAgentData:
    """`session` is either a ready Session (tests; the caller owns its lifetime) or a session
    factory: then every data call opens a SHORT session and closes it before returning, so no
    connection/transaction is held while the model thinks between tool calls (B3 #17)."""

    def __init__(
        self,
        session: Session | Callable[[], Session],
        project_id: uuid.UUID,
        *,
        index: QdrantIndex | None,
        embedder: Embedder | None,
    ) -> None:
        self._session = session
        self._project_id = project_id
        self._index = index
        self._embedder = embedder

    @contextmanager
    def _db(self) -> Iterator[Session]:
        if isinstance(self._session, Session):
            yield self._session
            return
        with self._session() as s:
            yield s

    def get_document(self, document_id: str) -> DocumentMeta | None:
        with self._db() as s:
            return self._get_document(s, document_id)

    def _get_document(self, s: Session, document_id: str) -> DocumentMeta | None:
        doc_uuid = _as_uuid(document_id)
        if doc_uuid is None:
            return None
        d = s.scalar(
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

    def list_documents(self, limit: int = 20) -> list[DocumentMeta]:
        """Newest-first documents of the bound project (ids the model may pass to tools)."""
        with self._db() as s:
            rows = s.scalars(
                select(Document)
                .where(Document.project_id == self._project_id)
                .order_by(Document.created_at.desc(), Document.id.desc())
                .limit(limit)
            )
            return [
                DocumentMeta(
                    document_id=str(d.id),
                    filename=d.filename_original,
                    doc_type=d.doc_type,
                    language=d.language,
                    page_count=d.page_count,
                    status=d.status,
                    created_at=d.created_at.isoformat(),
                )
                for d in rows
            ]

    def get_fields(self, document_id: str) -> list[FieldView]:
        with self._db() as s:
            return self._get_fields(s, document_id)

    def _get_fields(self, s: Session, document_id: str) -> list[FieldView]:
        doc_uuid = _as_uuid(document_id)
        if doc_uuid is None or self._get_document(s, document_id) is None:
            return []
        run_id = s.scalar(
            select(ProcessingJob.current_run_id)
            .where(ProcessingJob.document_id == doc_uuid, ProcessingJob.current_run_id.is_not(None))
            .order_by(ProcessingJob.created_at.desc(), ProcessingJob.id.desc())
            .limit(1)
        )
        if run_id is None:
            return []
        fields = list(
            s.scalars(
                select(ExtractedField)
                .where(ExtractedField.extraction_run_id == run_id)
                .options(selectinload(ExtractedField.evidence).selectinload(FieldEvidence.page))
                .order_by(ExtractedField.field_name)
            )
        )
        out: list[FieldView] = []
        for f in fields:
            latest: FieldReview | None = review_service.latest_review(s, doc_uuid, f.field_name)
            current = review_service.effective_value(f, latest)
            out.append(
                FieldView(
                    field_name=f.field_name,
                    value_type=f.value_type,
                    current_value=review_service.present(f.value_type, current),
                    raw_value=f.raw_value,
                    extracted_value=review_service.present(f.value_type, f.normalized_value),
                    corrected_by_reviewer=bool(
                        latest is not None
                        and latest.action == "correct"
                        and current != f.normalized_value
                    ),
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

    def list_findings(
        self,
        *,
        status: str | None = None,
        severity: str | None = None,
        category: str | None = None,
        offset: int = 0,
        limit: int = 10,
    ) -> FindingsView:
        with self._db() as s:
            run = validation_service.latest_run(s, self._project_id)
            if run is None:
                return FindingsView(validated=False)
            # project_id is bound server side AND required on the row (defense in depth)
            base = (
                ValidationFinding.project_id == self._project_id,
                ValidationFinding.validation_run_id == run.id,
            )
            conds = list(base)
            if status is not None:
                conds.append(ValidationFinding.status == status)
            if severity is not None:
                conds.append(ValidationFinding.severity == severity)
            if category is not None:
                conds.append(ValidationFinding.category == category)
            summary = s.execute(
                select(ValidationFinding.severity, ValidationFinding.status, func.count())
                .where(*base)
                .group_by(ValidationFinding.severity, ValidationFinding.status)
            ).all()
            by_sev: Counter[str] = Counter()
            by_status: Counter[str] = Counter()
            for sev, st, n in summary:
                by_sev[sev] += n
                by_status[st] += n
            total = s.scalar(select(func.count()).select_from(ValidationFinding).where(*conds)) or 0
            rows = s.scalars(
                select(ValidationFinding)
                .where(*conds)
                .order_by(
                    case(
                        (ValidationFinding.severity == "error", 0),
                        (ValidationFinding.severity == "warning", 1),
                        else_=2,
                    ),
                    ValidationFinding.created_at,
                    ValidationFinding.id,
                )
                .offset(offset)
                .limit(limit)
            ).all()
            return FindingsView(
                validated=True,
                run_id=str(run.id),
                run_status=run.status,
                total=total,
                offset=offset,
                by_severity=dict(by_sev),
                by_status=dict(by_status),
                items=[
                    FindingView(
                        finding_id=str(f.id),
                        category=f.category,
                        severity=f.severity,
                        rule_id=f.rule_id,
                        status=f.status,
                        explanation=f.explanation,
                        document_id=str(f.document_id) if f.document_id else None,
                        expected=format(f.expected, "f") if f.expected is not None else None,
                        actual=format(f.actual, "f") if f.actual is not None else None,
                        affected_fields=list(f.affected_fields or []),
                    )
                    for f in rows
                ],
            )
