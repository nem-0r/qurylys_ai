"""Unit tests for project-document indexing: chunk metadata, deterministic ids, filters."""

import uuid

import pytest

from qurylys.retrieval.chunking import Chunk, Corpus
from qurylys.retrieval.embedder import E5_REVISION, E5Embedder
from qurylys.retrieval.indexing import build_chunks, current_index_version, get_index_settings
from qurylys.retrieval.store import build_filter, point_id

PAGES = [
    (1, "Договор подряда № 12/24. Заказчик обязуется оплатить работы. " * 30),
    (3, "Приложение. Перечень работ по устройству фундаментов."),
]


def _chunks(run_id: uuid.UUID, version: str = "pd1") -> list[Chunk]:
    return build_chunks(
        PAGES,
        project_id="p-1",
        document_id="d-1",
        title="contract.pdf",
        run_id=run_id,
        index_version=version,
    )


def test_chunk_metadata_is_complete() -> None:
    run = uuid.uuid4()
    chunks = _chunks(run)
    assert len(chunks) > 2  # page 1 is long enough to be windowed
    for c in chunks:
        assert c.corpus is Corpus.PROJECT_DOCS
        assert (c.project_id, c.doc_id, c.title) == ("p-1", "d-1", "contract.pdf")
        assert c.index_version == "pd1" and c.extraction_run_id == str(run)
        assert c.language == "ru"
        assert c.page_no in (1, 3)
    assert {c.page_no for c in chunks} == {1, 3}


def test_ids_are_deterministic_across_runs_and_versioned() -> None:
    a, b = _chunks(uuid.uuid4()), _chunks(uuid.uuid4())
    ids_a = [point_id(c.doc_id, c.chunk_id, c.index_version) for c in a]
    ids_b = [point_id(c.doc_id, c.chunk_id, c.index_version) for c in b]
    assert ids_a == ids_b  # re-index overwrites the same points
    assert len(set(ids_a)) == len(ids_a)
    c = _chunks(uuid.uuid4(), version="pd2")
    assert not set(ids_a) & {point_id(x.doc_id, x.chunk_id, x.index_version) for x in c}


def test_project_docs_chunk_requires_project_id() -> None:
    with pytest.raises(ValueError, match="project_id"):
        Chunk(corpus=Corpus.PROJECT_DOCS, doc_id="d", chunk_id="w:0", title="t", text="x")


def test_filter_carries_project_and_version() -> None:
    flt = build_filter(Corpus.PROJECT_DOCS, project_id="p-1", index_version="pd1")
    assert flt is not None
    keys = {getattr(c, "key", None) for c in flt.must or []}
    assert {"project_id", "index_version"} <= keys
    with pytest.raises(ValueError):
        build_filter(Corpus.PROJECT_DOCS, index_version="pd1")


def test_e5_revision_is_pinned_and_state_starts_unloaded() -> None:
    assert len(E5_REVISION) == 40 and set(E5_REVISION) <= set("0123456789abcdef")
    e = E5Embedder()
    assert e.revision == E5_REVISION and e.state == "unloaded"
    assert get_index_settings().e5_revision == E5_REVISION
    assert current_index_version()


def test_readiness_gates_on_embedder_only_while_loading_or_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi.testclient import TestClient

    import qurylys.api.main as main
    from qurylys.api.v1.chat import _embedder

    class _Eng:
        def connect(self) -> "_Eng":
            return self

        def __enter__(self) -> "_Eng":
            return self

        def __exit__(self, *a: object) -> None: ...

        def execute(self, *_a: object) -> None: ...

    monkeypatch.setattr(main, "database_state", lambda: "ok")
    monkeypatch.setattr(main, "_redis_ok", lambda: True)
    monkeypatch.setattr(main, "storage_state", lambda: "ok")
    monkeypatch.setattr(main, "qdrant_state", lambda: "disabled")
    monkeypatch.setenv("QURYLYS_CHAT_PROVIDER", "ollama")
    monkeypatch.setenv("QURYLYS_CHAT_MODEL_ID", "m")
    monkeypatch.setenv("QURYLYS_INDEX_WARM_EMBEDDER", "true")  # hermetic: ignore a local .env
    get_index_settings.cache_clear()
    emb = _embedder()
    client = TestClient(main.app)
    monkeypatch.setattr(emb, "_state", "ready")
    assert client.get("/health/ready").status_code == 200
    monkeypatch.setattr(emb, "_state", "loading")
    r = client.get("/health/ready")
    assert r.status_code == 503 and r.json()["embedder"] == "loading"
    info = client.get("/health/retrieval").json()
    assert info["embedder"] == "loading" and info["revision"] == E5_REVISION
    monkeypatch.setenv("QURYLYS_INDEX_WARM_EMBEDDER", "false")
    get_index_settings.cache_clear()
    try:
        assert client.get("/health/ready").status_code == 200  # warm-up off: not gated
    finally:
        get_index_settings.cache_clear()
