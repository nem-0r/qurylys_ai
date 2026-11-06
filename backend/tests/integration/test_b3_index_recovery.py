# ruff: noqa: F811
"""B3 #13: the index reconciler catches a lost enqueue after reprocess and a lost Qdrant index."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker
from test_idx_pipeline import do_index, index, make_doc, pdf_with, process  # noqa: F401

from qurylys.db.models import Document
from qurylys.retrieval import indexing
from qurylys.retrieval.store import QdrantIndex
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def _age(sf: sessionmaker[Session], doc_id: uuid.UUID, **values: object) -> None:
    with sf() as s:
        s.execute(
            update(Document)
            .where(Document.id == doc_id)
            .values(updated_at=datetime.now(UTC) - timedelta(hours=1), **values)
        )
        s.commit()


def _indexed_doc(
    client: TestClient, sf: sessionmaker[Session], storage: LocalStorage, index: QdrantIndex
) -> tuple[uuid.UUID, uuid.UUID]:
    pid = client.post("/api/v1/projects", json={"name": "P"}).json()["id"]
    doc_id, job = make_doc(client, pid, pdf_with("Foundation slab granite 2400 mm"), "a.pdf")
    run = process(sf, storage, job)
    assert do_index(sf, storage, index, doc_id, run).status == "indexed"
    _age(sf, doc_id)
    return doc_id, run


def test_reprocess_with_lost_enqueue_is_reindexed(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
) -> None:
    doc_id, run = _indexed_doc(client, session_factory, storage, index)
    assert indexing.find_unindexed(session_factory) == []  # healthy: nothing to do
    # reprocess produced a newer run, but the enqueue was lost: doc still says `indexed`
    # with the OLD indexed_run_id and the current index_version
    _age(session_factory, doc_id, indexed_run_id=uuid.uuid4())
    assert indexing.find_unindexed(session_factory) == [(doc_id, run)]


def test_lost_qdrant_points_are_detected_and_reenqueued(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
) -> None:
    doc_id, run = _indexed_doc(client, session_factory, storage, index)
    calls: list[tuple[uuid.UUID, uuid.UUID]] = []
    assert indexing.sweep_unindexed(session_factory, lambda d, r: calls.append((d, r))) == 0
    with session_factory() as s:
        project_id = str(s.get_one(Document, doc_id).project_id)
    index.delete_document(indexing.Corpus.PROJECT_DOCS, str(doc_id), project_id=project_id)
    assert indexing.sweep_unindexed(session_factory, lambda d, r: calls.append((d, r))) == 1
    assert calls == [(doc_id, run)]


def test_missing_collection_is_detected(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
) -> None:
    doc_id, run = _indexed_doc(client, session_factory, storage, index)
    index.drop_collection(indexing.Corpus.PROJECT_DOCS)  # Qdrant restored empty / wiped
    calls: list[tuple[uuid.UUID, uuid.UUID]] = []
    assert indexing.sweep_unindexed(session_factory, lambda d, r: calls.append((d, r))) == 1
    assert calls == [(doc_id, run)]


def test_rebuild_all_from_originals(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
) -> None:
    doc_id, run = _indexed_doc(client, session_factory, storage, index)
    calls: list[tuple[uuid.UUID, uuid.UUID]] = []
    assert indexing.rebuild_all(session_factory, lambda d, r: calls.append((d, r))) == 1
    assert calls == [(doc_id, run)]
    with session_factory() as s:
        assert s.get_one(Document, doc_id).index_status == "not_indexed"


@pytest.mark.parametrize("version", [None, "obsolete-version"])
def test_failed_version_mismatch_is_not_automatically_republished(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
    version: str | None,
) -> None:
    doc_id, _run = _indexed_doc(client, session_factory, storage, index)
    _age(session_factory, doc_id, index_status="failed", index_version=version)
    published: list[tuple[uuid.UUID, uuid.UUID]] = []
    assert indexing.find_unindexed(session_factory) == []
    assert indexing.sweep_unindexed(session_factory, lambda d, r: published.append((d, r))) == 0
    assert published == []


@pytest.mark.parametrize("has_error", [True, False])
def test_ocr_failure_preserves_existing_index_generation(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
    monkeypatch: pytest.MonkeyPatch,
    has_error: bool,
) -> None:
    from qurylys.document_processing import pipeline
    from qurylys.retrieval.page_text import pdf_page_texts

    doc_id, old_run = _indexed_doc(client, session_factory, storage, index)
    count = index.count(indexing.Corpus.PROJECT_DOCS)
    assert count > 0
    receipt = client.post(f"/api/v1/documents/{doc_id}/reprocess", json={"methods": ["rule"]})
    assert receipt.status_code == 202
    run = process(session_factory, storage, uuid.UUID(receipt.json()["id"]))
    assert run != old_run
    result = pipeline.PipelineResult(
        status=pipeline.PipelineStatus.PARTIALLY_COMPLETED
        if has_error
        else pipeline.PipelineStatus.COMPLETED,
        pages=[pipeline.PageBlocks(page_no=1, blocks=[])],
        errors=[
            pipeline.StageError(
                stage="ocr", page_no=1, error_type="ocr_unavailable", message="private"
            )
        ]
        if has_error
        else [],
    )
    monkeypatch.setattr(pipeline, "run", lambda *_a, **_kw: result)
    if not has_error:
        outcome = do_index(
            session_factory,
            storage,
            index,
            doc_id,
            run,
            lambda path, ocr: pdf_page_texts(path, ocr=ocr),
        )
        assert outcome.status == "indexed" and outcome.chunks == 0
        assert index.count(indexing.Corpus.PROJECT_DOCS) == 0
        with session_factory() as s:
            doc = s.get_one(Document, doc_id)
            assert doc.index_status == "indexed"
            assert doc.indexed_run_id == run and doc.indexed_chunk_count == 0
        return
    with pytest.raises(RuntimeError, match="text extraction incomplete"):
        do_index(
            session_factory,
            storage,
            index,
            doc_id,
            run,
            lambda path, ocr: pdf_page_texts(path, ocr=ocr),
        )
    assert index.count(indexing.Corpus.PROJECT_DOCS) == count
    with session_factory() as s:
        doc = s.get_one(Document, doc_id)
        assert doc.index_status == "failed"
        assert doc.indexed_run_id == old_run and doc.indexed_chunk_count == count
        assert "private" not in (doc.index_error or "")
