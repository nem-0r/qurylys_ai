"""Persistent public chat history, replay, fencing and immutable events on real Postgres."""

import uuid

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from test_agent_chat import wire

from qurylys.agents.history import append_terminal, claim_turn
from qurylys.agents.schemas import ChatAnswer
from qurylys.agents.testing import ai
from qurylys.api.main import app
from qurylys.api.v1 import chat as chat_api
from qurylys.db.chat_models import ChatConversation, ChatMessage

pytestmark = pytest.mark.integration


def configured(sf, script=(), configured=True):
    model = wire(sf, list(script), configured=configured)
    app.dependency_overrides[chat_api.get_index] = lambda: None
    app.dependency_overrides[chat_api.get_embedder] = lambda: None
    return model


def test_history_reloads_public_answers_trace_without_model_and_deduplicates(
    client, project_id, session_factory
):
    model = configured(
        session_factory,
        [
            ai("", [("calculate_boq_line", {"quantity": "2", "unit_price": "10"})]),
            ai("<analysis>PRIVATE_REASONING</analysis>Итого 20.00."),
        ],
    )
    base = f"/api/v1/projects/{project_id}/chat"
    request = {
        "message": "Проверьте итог",
        "conversation_id": "opaque-session.v1",
        "request_id": str(uuid.uuid4()),
    }
    response = client.post(base, json=request)
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["answer"] == "Итого 20.00."
    assert answer["conversation_id"] == request["conversation_id"]
    assert "PRIVATE_REASONING" not in response.text
    assert model.invocations == 2
    replay = client.post(base, json=request)
    assert replay.status_code == 200 and replay.json() == answer
    assert model.invocations == 2
    conversations = client.get(f"{base}/conversations").json()
    assert [c["id"] for c in conversations["items"]] == [request["conversation_id"]]
    history = client.get(f"{base}/conversations/{request['conversation_id']}/messages")
    assert history.status_code == 200
    events = history.json()["items"]
    assert [event["kind"] for event in events] == ["user", "assistant"]
    assert events[0]["text"] == request["message"]
    assert events[1]["payload"]["answer"] == answer
    assert events[1]["payload"]["answer"]["tool_trace"][0]["tool"] == "calculate_boq_line"
    assert "PRIVATE_REASONING" not in history.text and model.invocations == 2
    mismatch = client.post(base, json={**request, "message": "Changed"})
    assert mismatch.status_code == 409
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ChatMessage)) == 2


def test_errors_replay_without_model_and_conversations_cannot_cross_projects(
    client, project_id, session_factory
):
    model = configured(session_factory, configured=False)
    base = f"/api/v1/projects/{project_id}/chat"
    request = {"message": "q", "conversation_id": "owned-by-A", "request_id": str(uuid.uuid4())}
    assert client.post(base, json=request).status_code == 503
    model = configured(session_factory, [ai("Уточните документ?")])
    assert client.post(base, json=request).status_code == 503
    assert model.invocations == 0
    other = client.post("/api/v1/projects", json={"name": "Other"}).json()["id"]
    other_base = f"/api/v1/projects/{other}/chat"
    assert client.get(f"{other_base}/conversations").json()["items"] == []
    assert client.get(f"{other_base}/conversations/owned-by-A/messages").status_code == 404
    assert (
        client.post(other_base, json={**request, "request_id": str(uuid.uuid4())}).status_code
        == 404
    )
    assert model.invocations == 0
    assert client.get(f"{base}/conversations/nonexistent/messages").status_code == 404
    assert client.post(base, json={**request, "request_id": str(uuid.uuid4())}).status_code == 200
    assert model.invocations == 1


def test_pending_duplicate_never_reexecutes_and_records_are_append_only(
    client, project_id, session_factory
):
    model = configured(session_factory, [ai("Уточните документ?")])
    rid = uuid.uuid4()
    with session_factory() as session:
        claim = claim_turn(session, uuid.UUID(project_id), "pending-session", rid, "q")
    response = client.post(
        f"/api/v1/projects/{project_id}/chat",
        json={"message": "q", "conversation_id": "pending-session", "request_id": str(rid)},
    )
    assert response.status_code == 409 and response.json()["type"].endswith("chat-request-pending")
    assert model.invocations == 0
    for statement in (
        "UPDATE chat_message SET text = 'changed'",
        "DELETE FROM chat_message",
        "TRUNCATE chat_message",
        "UPDATE chat_conversation SET public_id = 'changed'",
    ):
        with session_factory() as session:
            with pytest.raises(DBAPIError, match="append-only"):
                session.execute(text(statement))
            session.rollback()
    append_terminal(
        session_factory,
        claim,
        "assistant",
        {
            "answer": ChatAnswer(
                conversation_id="pending-session", model="scripted", answer="Saved"
            ).model_dump(mode="json")
        },
    )
    with pytest.raises(DBAPIError):
        append_terminal(session_factory, claim, "error", {"problem": {"status": 500}})


def test_history_and_conversation_pagination_are_bounded_and_scoped(
    client, project_id, session_factory
):
    pid = uuid.UUID(project_id)
    with session_factory() as session:
        for number in range(3):
            claim = claim_turn(session, pid, "first", uuid.uuid4(), f"Question {number}")
            append_terminal(
                session_factory,
                claim,
                "assistant",
                {
                    "answer": ChatAnswer(
                        conversation_id="first", model="scripted", answer=f"Answer {number}"
                    ).model_dump(mode="json")
                },
            )
        claim_turn(session, pid, "second", uuid.uuid4(), "new conversation")
    base = f"/api/v1/projects/{project_id}/chat/conversations"
    first = client.get(f"{base}?limit=1").json()
    assert first["items"][0]["id"] == "second"
    second = client.get(f"{base}?limit=1&cursor={first['next_cursor']}").json()
    assert second["items"][0]["id"] == "first" and second["next_cursor"] is None
    collected = []
    cursor = None
    while True:
        page = client.get(
            f"{base}/first/messages?limit=3" + (f"&cursor={cursor}" if cursor else "")
        ).json()
        assert len(page["items"]) <= 3
        collected = page["items"] + collected
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(collected) == len({item["id"] for item in collected}) == 6
    assert [item["text"] for item in collected if item["kind"] == "user"] == [
        "Question 0",
        "Question 1",
        "Question 2",
    ]
    assert client.get(f"{base}/first/messages?limit=51").status_code == 422
    assert client.get(f"{base}?limit=0").status_code == 422


def test_turn_quota_keeps_replay_available_and_fresh_conversation_allowed(
    client, project_id, session_factory, monkeypatch
):
    from qurylys.agents import history

    monkeypatch.setattr(history, "MAX_TURNS", 1)
    model = configured(session_factory, [ai("Уточните документ?"), ai("Другой документ?")])
    base = f"/api/v1/projects/{project_id}/chat"
    request = {"message": "q", "conversation_id": "full", "request_id": str(uuid.uuid4())}
    assert client.post(base, json=request).status_code == 200
    assert client.post(base, json={**request, "request_id": str(uuid.uuid4())}).status_code == 429
    assert client.post(base, json=request).status_code == 200
    assert model.invocations == 1
    assert client.post(base, json={"message": "new"}).status_code == 200
    assert model.invocations == 2


def test_concurrent_duplicate_claims_have_one_durable_user_event(project_id, session_factory):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from qurylys.core.errors import ApiProblem

    barrier = threading.Barrier(2)
    request_id = uuid.uuid4()

    def attempt():
        with session_factory() as session:
            barrier.wait(timeout=5)
            try:
                claim_turn(session, uuid.UUID(project_id), "concurrent", request_id, "q")
                return "claimed"
            except ApiProblem as problem:
                assert problem.slug == "chat-request-pending"
                return "pending"

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.submit(attempt), pool.submit(attempt)
        assert sorted([first.result(timeout=10), second.result(timeout=10)]) == [
            "claimed",
            "pending",
        ]
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ChatMessage)) == 1
        assert session.scalar(select(func.count()).select_from(ChatConversation)) == 1


def test_document_citations_survive_history_reload(client, project_id, session_factory):
    from decimal import Decimal

    from test_agent_chat import add_doc

    from qurylys.db.models import (
        DocumentPage,
        ExtractedField,
        ExtractionRun,
        FieldEvidence,
        ProcessingJob,
    )

    doc_id = add_doc(session_factory, project_id)
    with session_factory.begin() as session:
        page = DocumentPage(
            document_id=uuid.UUID(doc_id),
            page_no=1,
            width=Decimal(600),
            height=Decimal(800),
            rotation=0,
            has_text_layer=True,
        )
        run = ExtractionRun(
            document_id=uuid.UUID(doc_id),
            pipeline_version="history-test",
            methods=["rule"],
            status="completed",
        )
        session.add_all([page, run])
        session.flush()
        session.add(
            ProcessingJob(document_id=uuid.UUID(doc_id), status="COMPLETED", current_run_id=run.id)
        )
        field = ExtractedField(
            extraction_run_id=run.id,
            field_name="total_amount",
            value_type="decimal",
            normalized_value="100.00",
            normalized_decimal=Decimal(100),
            method="rule",
            evidence_status="located",
        )
        session.add(field)
        session.flush()
        session.add(
            FieldEvidence(
                extracted_field_id=field.id,
                document_page_id=page.id,
                bbox=[Decimal(10), Decimal(20), Decimal(100), Decimal(40)],
                text_span="Сумма 100.00",
                source="text_layer",
            )
        )
    model = configured(
        session_factory,
        [ai("", [("get_extracted_fields", {"document_id": doc_id})]), ai("Сумма 100.00 [S1].")],
    )
    base = f"/api/v1/projects/{project_id}/chat"
    response = client.post(base, json={"message": "Какая сумма?", "conversation_id": "citations"})
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["citations"][0]["document_id"] == doc_id
    history = client.get(f"{base}/conversations/citations/messages").json()
    assert history["items"][1]["payload"]["answer"]["citations"] == answer["citations"]
    assert model.invocations == 2
