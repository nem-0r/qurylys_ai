"""Needs local Qdrant: docker compose -f infra/docker-compose.yml --profile rag up -d qdrant"""

import uuid
from collections.abc import Iterator

import pytest
from qdrant_client import QdrantClient

from qurylys.retrieval.chunking import Chunk, Corpus
from qurylys.retrieval.embedder import HashingEmbedder
from qurylys.retrieval.store import QdrantIndex

pytestmark = pytest.mark.integration

URL = "http://localhost:6333"


@pytest.fixture
def index() -> Iterator[QdrantIndex]:
    try:
        client = QdrantClient(url=URL, timeout=3)
        client.get_collections()
    except Exception as exc:
        pytest.skip(f"Qdrant not available: {exc}")
    idx = QdrantIndex(client, prefix=f"test_{uuid.uuid4().hex[:8]}_")
    emb = HashingEmbedder()
    for corpus in Corpus:
        idx.ensure_collection(corpus, emb.dim)
    yield idx
    for corpus in Corpus:
        idx.drop_collection(corpus)


def _proj(project_id: str, doc_id: str, n: int, text: str) -> Chunk:
    return Chunk(
        corpus=Corpus.PROJECT_DOCS,
        doc_id=doc_id,
        chunk_id=f"w:{n:05d}",
        title="t",
        text=text,
        project_id=project_id,
        language="ru",
        page_no=1,
    )


def test_upsert_is_idempotent_and_search_ranks(index: QdrantIndex) -> None:
    emb = HashingEmbedder()
    chunks = [
        Chunk(
            corpus=Corpus.NORMS,
            doc_id="n1",
            chunk_id="4.4.1:0",
            title="t",
            clause_id="4.4.1",
            text="глубина заложения фундаментов",
            language="ru",
        ),
        Chunk(
            corpus=Corpus.NORMS,
            doc_id="n1",
            chunk_id="5.1:1",
            title="t",
            clause_id="5.1",
            text="сметная прибыль учитывается в размере пяти процентов",
            language="ru",
        ),
    ]
    vecs = emb.embed_documents([c.text for c in chunks])
    index.upsert(chunks, vecs)
    index.upsert(chunks, vecs)
    assert index.count(Corpus.NORMS) == 2
    hits = index.search(Corpus.NORMS, emb.embed_query("глубина заложения фундамента"), limit=2)
    assert hits[0].clause_id == "4.4.1" and hits[0].text == chunks[0].text
    only_ru = index.search(Corpus.NORMS, emb.embed_query("прибыль"), languages=["kk"])
    assert only_ru == []


def test_project_boundary_is_enforced(index: QdrantIndex) -> None:
    emb = HashingEmbedder()
    a = _proj("pA", "docA", 0, "договор подряда сумма 100 000 тенге")
    b = _proj("pB", "docB", 0, "договор подряда сумма 100 000 тенге")
    index.upsert([a, b], emb.embed_documents([a.text, b.text]))
    q = emb.embed_query("договор подряда сумма")
    res_a = index.search(Corpus.PROJECT_DOCS, q, project_id="pA", limit=10)
    assert [h.project_id for h in res_a] == ["pA"]
    res_b = index.search(Corpus.PROJECT_DOCS, q, project_id="pB", limit=10)
    assert [h.doc_id for h in res_b] == ["docB"]
    with pytest.raises(ValueError):
        index.search(Corpus.PROJECT_DOCS, q)  # no project -> refused before reaching Qdrant


def test_delete_document_scoped_to_project(index: QdrantIndex) -> None:
    emb = HashingEmbedder()
    a = _proj("pA", "same", 0, "акт выполненных работ")
    b = _proj("pB", "same", 0, "акт выполненных работ")
    index.upsert([a, b], emb.embed_documents([a.text, b.text]))
    index.delete_document(Corpus.PROJECT_DOCS, "same", project_id="pA")
    assert index.count(Corpus.PROJECT_DOCS) == 1


def test_hybrid_finds_exact_clause_number_and_respects_project_boundary(
    index: QdrantIndex,
) -> None:
    emb = HashingEmbedder()
    a = _proj("pA", "docA", 0, "пункт 5.2.1 гарантийный срок двадцать четыре месяца")
    b = _proj("pB", "docB", 0, "пункт 5.2.1 гарантийный срок двадцать четыре месяца")
    c = _proj("pA", "docA", 1, "сметная прибыль учитывается отдельно")
    index.upsert([a, b, c], emb.embed_documents([x.text for x in (a, b, c)]))
    q = "гарантийный срок 5.2.1"
    for mode in ("sparse", "hybrid"):
        hits = index.search(
            Corpus.PROJECT_DOCS, emb.embed_query(q), project_id="pA", query_text=q, mode=mode
        )  # type: ignore[arg-type]
        assert hits and hits[0].chunk_id == "w:00000"
        assert {h.project_id for h in hits} == {"pA"}
    with pytest.raises(ValueError):
        index.search(Corpus.PROJECT_DOCS, emb.embed_query(q), query_text=q, mode="hybrid")
