"""Chat endpoint: fake chat model + real Postgres + real Qdrant norms collection."""

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from qurylys.agents.guard import GuardedChat
from qurylys.agents.model import ChatSettings
from qurylys.agents.testing import ScriptedChatModel, ai
from qurylys.api.main import app
from qurylys.api.v1 import chat as chat_api
from qurylys.core.config import Settings
from qurylys.db.models import Document
from qurylys.db.research_models import LlmCallLedger
from qurylys.inference.base import LedgerWriter, ModelConfig
from qurylys.research.ledger import DbLedgerWriter
from qurylys.retrieval.store import QdrantIndex

pytestmark = pytest.mark.integration

QDRANT_URL = "http://localhost:6333"


class FixedEmbedder:
    """Returns a stored norm vector so the real index returns a real clause."""

    model_id = "fixed"
    dim = 384

    def __init__(self, vector: list[float]) -> None:
        self._v = vector

    def embed_query(self, text: str) -> list[float]:
        return self._v

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._v for _ in texts]


@pytest.fixture
def qdrant() -> Iterator[tuple[QdrantIndex, FixedEmbedder, dict[str, Any]]]:
    try:
        client = QdrantClient(url=QDRANT_URL, timeout=3)
        if not client.collection_exists("norms"):
            pytest.skip("norms collection not present")
        pts, _ = client.scroll("norms", limit=1, with_vectors=True, with_payload=True)
    except Exception as exc:
        pytest.skip(f"Qdrant not available: {exc}")
    assert pts
    raw = pts[0].vector
    # Collection uses named vectors since hybrid retrieval ({"dense": [...], "bm25": sparse}).
    dense = raw.get("dense") if isinstance(raw, dict) else raw
    assert isinstance(dense, list)
    yield QdrantIndex(client), FixedEmbedder(list(dense)), dict(pts[0].payload or {})


def wire(
    session_factory: sessionmaker[Session],
    script: list[Any],
    *,
    hosted: bool = False,
    configured: bool = True,
    index: QdrantIndex | None = None,
    embedder: FixedEmbedder | None = None,
) -> ScriptedChatModel:
    model = ScriptedChatModel.from_script(script)
    cs = ChatSettings(
        provider="ollama" if configured else None, model_id="fake-model" if configured else None
    )

    def factory(
        config: ModelConfig, settings: Settings, ledger: LedgerWriter, pid: str, ok: bool
    ) -> GuardedChat:
        return GuardedChat(
            model,
            config,
            ledger,
            is_hosted=hosted,
            hosted_enabled=False,
            budget_usd=1,
            project_id=pid,
        )

    app.dependency_overrides[chat_api.get_chat_settings] = lambda: cs
    app.dependency_overrides[chat_api.get_chat_factory] = lambda: factory
    app.dependency_overrides[chat_api.get_chat_ledger] = lambda: DbLedgerWriter(session_factory)
    if index is not None and embedder is not None:
        app.dependency_overrides[chat_api.get_index] = lambda: index
        app.dependency_overrides[chat_api.get_embedder] = lambda: embedder
    return model


def add_doc(sf: sessionmaker[Session], project_id: str) -> str:
    with sf.begin() as s:
        d = Document(
            project_id=uuid.UUID(project_id),
            filename_original="c.pdf",
            storage_key=f"{project_id}/{uuid.uuid4()}",
            sha256=uuid.uuid4().hex * 2,
            size_bytes=10,
            page_count=3,
        )
        s.add(d)
        s.flush()
        return str(d.id)


def test_503_when_no_model_configured(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session]
) -> None:
    wire(session_factory, [], configured=False)
    r = client.post(f"/api/v1/projects/{project_id}/chat", json={"message": "hi"})
    assert r.status_code == 503
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["type"].endswith("/model-not-configured")


def test_404_unknown_project(client: TestClient, session_factory: sessionmaker[Session]) -> None:
    wire(session_factory, [])
    r = client.post(f"/api/v1/projects/{uuid.uuid4()}/chat", json={"message": "hi"})
    assert r.status_code == 404


def test_validation_problem_json(client: TestClient, project_id: str) -> None:
    r = client.post(f"/api/v1/projects/{project_id}/chat", json={"message": "  "})
    assert r.status_code == 422
    assert r.headers["content-type"].startswith("application/problem+json")


def test_norm_question_returns_clause_citation_from_real_qdrant(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    qdrant: tuple[QdrantIndex, FixedEmbedder, dict[str, Any]],
) -> None:
    index, emb, payload = qdrant
    wire(
        session_factory,
        [
            ai("", [("search_norms", {"query": "траншея", "k": 3})]),
            ai("См. норму [S1]."),
        ],
        index=index,
        embedder=emb,
    )
    r = client.post(
        f"/api/v1/projects/{project_id}/chat",
        json={"message": "Что говорят нормы?", "conversation_id": "conv-1"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) >= {"answer", "citations", "tool_trace", "model", "usage", "warnings"}
    assert body["conversation_id"] == "conv-1" and body["model"] == "fake-model"
    cit = body["citations"][0]
    assert cit["kind"] == "norm" and cit["clause_id"] == payload["clause_id"]
    assert body["tool_trace"][0]["tool"] == "search_norms"
    assert body["tool_trace"][0]["status"] == "ok"
    with session_factory() as s:
        rows = s.scalars(
            select(LlmCallLedger).where(LlmCallLedger.project_id == uuid.UUID(project_id))
        ).all()
    assert [(x.purpose, x.outcome) for x in rows] == [("chat", "ok"), ("chat", "ok")]


def test_project_docs_not_indexed_is_explicit_empty_and_foreign_doc_blocked(
    client: TestClient,
    session_factory: sessionmaker[Session],
    qdrant: tuple[QdrantIndex, FixedEmbedder, dict[str, Any]],
) -> None:
    index, emb, _ = qdrant
    p1 = client.post("/api/v1/projects", json={"name": "A"}).json()["id"]
    p2 = client.post("/api/v1/projects", json={"name": "B"}).json()["id"]
    own = add_doc(session_factory, p1)
    foreign = add_doc(session_factory, p2)
    wire(
        session_factory,
        [
            ai(
                "",
                [
                    ("search_documents", {"query": "оплата"}),
                    ("get_document_metadata", {"document_id": own}),
                    ("get_document_metadata", {"document_id": foreign}),
                    ("get_extracted_fields", {"document_id": own}),
                ],
            ),
            ai("не найдено в документах"),
        ],
        index=index,
        embedder=emb,
    )
    r = client.post(f"/api/v1/projects/{p1}/chat", json={"message": "оплата?"})
    assert r.status_code == 200, r.text
    trace = r.json()["tool_trace"]
    assert [t["status"] for t in trace] == ["empty", "ok", "error", "empty"]
    assert "not found in this project" in trace[2]["result_summary"]
    assert "c.pdf" not in trace[2]["result_summary"]


def test_hosted_without_budget_gets_429_and_ledger_row(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session]
) -> None:
    model = wire(session_factory, [ai("hi")], hosted=True)
    r = client.post(f"/api/v1/projects/{project_id}/chat", json={"message": "hi"})
    assert r.status_code == 429
    assert r.json()["type"].endswith("/budget-exceeded")
    assert model.invocations == 0
    with session_factory() as s:
        row = s.scalars(
            select(LlmCallLedger).where(LlmCallLedger.project_id == uuid.UUID(project_id))
        ).one()
    assert (row.purpose, row.outcome) == ("chat", "budget_refused")


@pytest.fixture(autouse=True)
def _cleanup() -> Iterator[None]:
    yield
    for dep in (
        chat_api.get_chat_settings,
        chat_api.get_chat_factory,
        chat_api.get_chat_ledger,
        chat_api.get_index,
        chat_api.get_embedder,
    ):
        app.dependency_overrides.pop(dep, None)
