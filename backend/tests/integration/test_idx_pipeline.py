"""upload -> process -> index task -> search, against real Qdrant + HashingEmbedder."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker
from test_api_projects_documents import upload

from qurylys.agents.data import SqlAgentData
from qurylys.db.models import Document, ExtractionRun
from qurylys.jobs import tasks
from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner
from qurylys.jobs.service import Outcome, run_job
from qurylys.retrieval import indexing
from qurylys.retrieval.chunking import Corpus
from qurylys.retrieval.embedder import HashingEmbedder
from qurylys.retrieval.indexing import index_document
from qurylys.retrieval.store import QdrantIndex
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration

URL = "http://localhost:6333"
EMB = HashingEmbedder()


@pytest.fixture
def index() -> Iterator[QdrantIndex]:
    try:
        client = QdrantClient(url=URL, timeout=3)
        client.get_collections()
    except Exception as exc:
        pytest.skip(f"Qdrant not available: {exc}")
    idx = QdrantIndex(client, prefix=f"test_idx_{uuid.uuid4().hex[:8]}_")
    indexing.set_backends(idx, EMB)
    indexing.get_index_settings.cache_clear()
    yield idx
    indexing.set_backends(None, None)
    idx.drop_collection(Corpus.PROJECT_DOCS) if client.collection_exists(
        f"{idx._prefix}project_docs"
    ) else None
    indexing.get_index_settings.cache_clear()


def pdf_with(text: str) -> bytes:
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    page = doc.new_page(width=595, height=842)
    page.insert_textbox(pymupdf.Rect(40, 40, 555, 800), text, fontname="helv", fontsize=11)
    data: bytes = doc.tobytes()
    return data


def make_doc(
    client: TestClient, project_id: str, data: bytes, name: str
) -> tuple[uuid.UUID, uuid.UUID]:
    body = upload(client, project_id, data, name).json()
    return uuid.UUID(body["document_id"]), uuid.UUID(body["job_id"])


def process(sf: sessionmaker[Session], storage: LocalStorage, job_id: uuid.UUID) -> uuid.UUID:
    out = run_job(job_id, session_factory=sf, storage=storage, runner=PymupdfPipelineRunner())
    assert out in (Outcome.COMPLETED, Outcome.PARTIAL)
    with sf() as s:
        doc_id = s.scalar(
            select(ExtractionRun.document_id).order_by(ExtractionRun.created_at.desc())
        )
        assert doc_id is not None
        run = indexing.latest_run_id(s, doc_id)
        assert run is not None
        return run


def do_index(
    sf: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
    doc_id: uuid.UUID,
    run_id: uuid.UUID,
    text_source: object = None,
) -> indexing.IndexResult:
    kw = {"text_source": text_source} if text_source is not None else {}
    return index_document(
        doc_id,
        run_id,
        session_factory=sf,
        storage=storage,
        index=index,
        embedder=EMB,
        **kw,  # type: ignore[arg-type]
    )


def agent_data(sf: sessionmaker[Session], index: QdrantIndex, project_id: str) -> SqlAgentData:
    return SqlAgentData(sf(), uuid.UUID(project_id), index=index, embedder=EMB)


def state_of(sf: sessionmaker[Session], doc_id: uuid.UUID) -> Document:
    with sf() as s:
        return s.get_one(Document, doc_id)


def test_upload_process_index_search_and_cross_project_isolation(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
) -> None:
    pa = client.post("/api/v1/projects", json={"name": "A"}).json()["id"]
    pb = client.post("/api/v1/projects", json={"name": "B"}).json()["id"]
    a_doc, a_job = make_doc(
        client,
        pa,
        pdf_with("Fundament depth foundation slab granite alpha-marker 2400 mm"),
        "a.pdf",
    )
    b_doc, b_job = make_doc(
        client, pb, pdf_with("Secret tender price zebra-marker 999 confidential"), "b.pdf"
    )
    assert state_of(session_factory, a_doc).index_status == "not_indexed"

    a_run = process(session_factory, storage, a_job)
    # default text source = isolated child process (the real production path)
    res = do_index(session_factory, storage, index, a_doc, a_run)
    assert res.status == "indexed" and res.chunks >= 1
    doc = state_of(session_factory, a_doc)
    assert (doc.index_status, doc.index_version, doc.indexed_run_id) == (
        "indexed",
        indexing.current_index_version(),
        a_run,
    )
    assert doc.indexed_chunk_count == res.chunks and doc.indexed_at is not None

    b_run = process(session_factory, storage, b_job)
    assert do_index(session_factory, storage, index, b_doc, b_run).status == "indexed"

    hits = agent_data(session_factory, index, pa).search_project_docs("alpha-marker foundation", 5)
    assert hits and hits[0].doc_id == str(a_doc) and hits[0].project_id == pa
    assert hits[0].page_no == 1 and "alpha-marker" in (hits[0].text or "")

    # adversarial: B's content must be unreachable from A by query, doc_ids filter or text
    for q in ("zebra-marker", "Secret tender price confidential 999"):
        got = agent_data(session_factory, index, pa).search_project_docs(q, 20)
        assert all(h.doc_id == str(a_doc) and h.project_id == pa for h in got)
        assert not any("zebra" in (h.text or "") for h in got)
    forced = index.search(
        Corpus.PROJECT_DOCS,
        EMB.embed_query("zebra-marker"),
        project_id=pa,
        doc_ids=[str(b_doc)],
        query_text="zebra-marker",
    )
    assert forced == []
    own = agent_data(session_factory, index, pb).search_project_docs("zebra-marker", 5)
    assert own and own[0].doc_id == str(b_doc)


def test_reprocess_replaces_points_and_stale_run_is_superseded(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
) -> None:
    pid = client.post("/api/v1/projects", json={"name": "P"}).json()["id"]
    doc_id, job1 = make_doc(client, pid, pdf_with("base"), "r.pdf")
    run1 = process(session_factory, storage, job1)

    long_old = [(1, "старый текст про бетон " * 120), (2, "старая вторая страница")]
    assert (
        do_index(session_factory, storage, index, doc_id, run1, lambda _p, _o: long_old).chunks > 3
    )
    old_count = index.count(Corpus.PROJECT_DOCS, doc_id=str(doc_id))
    assert old_count > 3
    # idempotent: same run twice -> same number of points
    do_index(session_factory, storage, index, doc_id, run1, lambda _p, _o: long_old)
    assert index.count(Corpus.PROJECT_DOCS, doc_id=str(doc_id)) == old_count

    r = client.post(f"/api/v1/documents/{doc_id}/reprocess", json={"methods": ["rule"]})
    assert r.status_code == 202
    run2 = process(session_factory, storage, uuid.UUID(r.json()["id"]))
    assert run2 != run1

    # a late task for the superseded run must not touch the index
    assert do_index(session_factory, storage, index, doc_id, run1).status == "superseded"
    assert index.count(Corpus.PROJECT_DOCS, doc_id=str(doc_id)) == old_count

    new = [(1, "новый короткий текст про арматуру")]
    assert do_index(session_factory, storage, index, doc_id, run2, lambda _p, _o: new).chunks == 1
    assert index.count(Corpus.PROJECT_DOCS, doc_id=str(doc_id)) == 1  # old points gone
    d = agent_data(session_factory, index, pid)
    assert [h.text for h in d.search_project_docs("арматуру", 5)] == [new[0][1]]
    assert not any("старый" in (h.text or "") for h in d.search_project_docs("старый бетон", 5))
    assert state_of(session_factory, doc_id).indexed_run_id == run2


def test_delete_removes_points_and_resets_state(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
) -> None:
    pid = client.post("/api/v1/projects", json={"name": "P"}).json()["id"]
    d1, j1 = make_doc(client, pid, pdf_with("one"), "1.pdf")
    d2, j2 = make_doc(client, pid, pdf_with("two"), "2.pdf")
    for d, j in ((d1, j1), (d2, j2)):
        run = process(session_factory, storage, j)
        text = [(1, f"текст {d}")]
        do_index(session_factory, storage, index, d, run, lambda _p, _o, t=text: t)
    indexing.remove_document_index(d1, uuid.UUID(pid), index=index, session_factory=session_factory)
    assert index.count(Corpus.PROJECT_DOCS, doc_id=str(d1)) == 0
    assert index.count(Corpus.PROJECT_DOCS, doc_id=str(d2)) == 1  # neighbour untouched
    assert state_of(session_factory, d1).index_status == "not_indexed"


def test_search_filters_current_version_and_gc(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pid = client.post("/api/v1/projects", json={"name": "P"}).json()["id"]
    doc_id, job = make_doc(client, pid, pdf_with("v"), "v.pdf")
    run = process(session_factory, storage, job)
    do_index(
        session_factory, storage, index, doc_id, run, lambda _p, _o: [(1, "версия один текст")]
    )
    monkeypatch.setenv("QURYLYS_INDEX_PROJECT_INDEX_VERSION", "pd2")
    indexing.get_index_settings.cache_clear()
    d = agent_data(session_factory, index, pid)
    assert d.search_project_docs("версия текст", 5) == []  # old version is invisible
    # sweeper sees the version mismatch (grace 0 so the fresh row qualifies)
    monkeypatch.setenv("QURYLYS_INDEX_SWEEP_GRACE_S", "0")
    indexing.get_index_settings.cache_clear()
    assert indexing.find_unindexed(session_factory) == [(doc_id, run)]
    do_index(session_factory, storage, index, doc_id, run, lambda _p, _o: [(1, "версия два текст")])
    assert [h.text for h in d.search_project_docs("версия текст", 5)] == ["версия два текст"]
    assert index.count(Corpus.PROJECT_DOCS) == 1  # pd1 point was replaced, not accumulated
    assert indexing.find_unindexed(session_factory) == []
    # GC helper: a stray pd1 point is removed, current stays
    index.upsert(
        indexing.build_chunks(
            [(1, "stray")],
            project_id=pid,
            document_id=doc_id,
            title="t",
            run_id=run,
            index_version="pd0",
        ),
        EMB.embed_documents(["stray"]),
    )
    assert index.count(Corpus.PROJECT_DOCS) == 2
    indexing.gc_old_versions(index)
    assert index.count(Corpus.PROJECT_DOCS) == 1


def test_enqueue_after_processing_and_sweeper(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pid = client.post("/api/v1/projects", json={"name": "P"}).json()["id"]
    doc_id, job = make_doc(client, pid, pdf_with("x"), "x.pdf")
    calls: list[tuple[uuid.UUID, uuid.UUID]] = []
    from qurylys.jobs import dispatch

    monkeypatch.setattr(dispatch, "enqueue_index_document", lambda d, r: calls.append((d, r)))
    assert tasks.enqueue_index_after_processing(job, session_factory) is False  # no run yet
    run = process(session_factory, storage, job)
    assert tasks.enqueue_index_after_processing(job, session_factory) is True
    assert calls == [(doc_id, run)]

    # sweeper: stale-enough unindexed document is re-enqueued, a fresh one is left alone
    assert indexing.find_unindexed(session_factory) == []  # within grace period
    with session_factory() as s:
        s.execute(
            update(Document)
            .where(Document.id == doc_id)
            .values(updated_at=datetime.now(UTC) - timedelta(hours=1))
        )
        s.commit()
    assert indexing.sweep_unindexed(session_factory, lambda d, r: calls.append((d, r))) == 1
    assert calls[-1] == (doc_id, run)


def test_failed_index_is_recorded(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
) -> None:
    pid = client.post("/api/v1/projects", json={"name": "P"}).json()["id"]
    doc_id, job = make_doc(client, pid, pdf_with("x"), "x.pdf")
    run = process(session_factory, storage, job)

    def boom(_p: Path, _o: bool) -> list[tuple[int, str]]:
        raise RuntimeError("secret text must not leak")

    with pytest.raises(RuntimeError):
        do_index(session_factory, storage, index, doc_id, run, boom)
    d = state_of(session_factory, doc_id)
    assert d.index_status == "failed" and d.index_error == "RuntimeError"


def test_ensure_collection_idempotent(index: QdrantIndex) -> None:
    indexing.ensure_project_docs_collection(index, EMB.dim)
    indexing.ensure_project_docs_collection(index, EMB.dim)
    assert index.count(Corpus.PROJECT_DOCS) == 0


def test_document_above_page_cap_is_indexed_as_explicit_partial(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
) -> None:
    """Regression: >500 pages (synthetic, generated here) failed with a bare RuntimeError."""
    from qurylys.document_processing.pipeline import DEFAULT_MAX_PAGES

    total = DEFAULT_MAX_PAGES + 7
    pdf = pymupdf.open()  # type: ignore[no-untyped-call]
    for i in range(total):
        pdf.new_page(width=300, height=300).insert_text((20, 50), f"estimate row {i} concrete")
    pid = client.post("/api/v1/projects", json={"name": "Big"}).json()["id"]
    doc_id, job_id = make_doc(client, pid, pdf.tobytes(), "big.pdf")
    run = process(session_factory, storage, job_id)

    res = do_index(session_factory, storage, index, doc_id, run)  # real isolated child

    assert res.status == "indexed" and res.chunks >= DEFAULT_MAX_PAGES
    assert res.coverage_note == f"partial:limit_exceeded:pages:{DEFAULT_MAX_PAGES}/{total}"
    doc = state_of(session_factory, doc_id)
    assert doc.index_status == "indexed"
    assert doc.index_error == res.coverage_note
    assert doc.indexed_chunk_count == res.chunks


def test_failed_index_stores_class_and_reason_not_text(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
) -> None:
    from qurylys.retrieval.page_text import TextExtractionIncomplete

    doc_id, job_id = make_doc(
        client,
        client.post("/api/v1/projects", json={"name": "F"}).json()["id"],
        pdf_with("some private words"),
        "f.pdf",
    )
    run = process(session_factory, storage, job_id)

    def boom(_p: Path, _ocr: bool) -> list[tuple[int, str]]:
        raise TextExtractionIncomplete("text_incomplete:inspect")

    with pytest.raises(TextExtractionIncomplete):
        do_index(session_factory, storage, index, doc_id, run, text_source=boom)
    doc = state_of(session_factory, doc_id)
    assert doc.index_status == "failed"
    assert doc.index_error == "TextExtractionIncomplete:text_incomplete:inspect"
