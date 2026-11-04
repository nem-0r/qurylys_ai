"""B3 #14 (SQL adapter, project scope) and #17 (no DB connection held during inference)."""

import uuid
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatResult
from pydantic import Field
from sqlalchemy.orm import Session, sessionmaker
from test_agent_chat import add_doc, wire

from qurylys.agents.data import SqlAgentData
from qurylys.agents.testing import ScriptedChatModel, ai
from qurylys.api.main import app
from qurylys.api.v1 import chat as chat_api
from qurylys.db.models import ValidationFinding, ValidationRun

pytestmark = pytest.mark.integration


def _run(s: Session, pid: uuid.UUID, n_findings: int, label: str) -> None:
    run = ValidationRun(project_id=pid, status="completed", rules_version="t", config={})
    s.add(run)
    s.flush()
    for i in range(n_findings):
        s.add(
            ValidationFinding(
                validation_run_id=run.id,
                project_id=pid,
                category="arithmetic_mismatch",
                severity="error" if i % 2 == 0 else "warning",
                rule_id="R",
                subject_key=f"{label}-{i}",
                explanation=f"{label} finding {i}",
                expected=Decimal("100"),
                actual=Decimal("120"),
                fingerprint=f"{label}{i}".ljust(8, "x"),
            )
        )


def test_sql_list_findings_is_project_scoped_latest_run_and_paginated(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    pa = uuid.UUID(client.post("/api/v1/projects", json={"name": "A"}).json()["id"])
    pb = uuid.UUID(client.post("/api/v1/projects", json={"name": "B"}).json()["id"])
    with session_factory.begin() as s:
        _run(s, pa, 3, "old")  # superseded run
        _run(s, pa, 5, "A")
        _run(s, pb, 2, "B")
    data = SqlAgentData(session_factory, pa, index=None, embedder=None)
    v = data.list_findings(limit=2)
    assert v.validated and v.total == 5 and len(v.items) == 2
    assert all(f.explanation.startswith("A ") for f in v.items)  # latest run only, own project
    assert v.by_severity == {"error": 3, "warning": 2}
    page2 = data.list_findings(limit=2, offset=2)
    assert {f.finding_id for f in v.items}.isdisjoint(f.finding_id for f in page2.items)
    assert data.list_findings(severity="warning").total == 2
    nobody = SqlAgentData(session_factory, uuid.uuid4(), index=None, embedder=None)
    assert nobody.list_findings().validated is False


class ProbeModel(ScriptedChatModel):
    """Records how many pooled connections are checked out while the model is 'thinking'."""

    pool: Any = None
    checked_out: list[int] = Field(default_factory=list)

    def _generate(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kw: Any
    ) -> ChatResult:
        self.checked_out.append(self.pool.checkedout())
        return super()._generate(messages, stop, run_manager, **kw)


def test_chat_holds_no_db_connection_during_inference(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    pid = client.post("/api/v1/projects", json={"name": "P"}).json()["id"]
    doc = add_doc(session_factory, pid)
    model = wire(
        session_factory,
        [
            ai("", [("get_extracted_fields", {"document_id": doc})]),
            ai("не найдено в документах"),
        ],
    )
    probe = ProbeModel(messages=iter([]), pool=session_factory.kw["bind"].pool)
    probe.messages = model.messages  # reuse the scripted turns
    # route the factory's model to the probe
    from qurylys.agents.guard import GuardedChat
    from qurylys.research.ledger import DbLedgerWriter

    def factory(config: Any, settings: Any, ledger: Any, pid_: str, ok: bool) -> GuardedChat:
        return GuardedChat(
            probe, config, ledger, is_hosted=False, hosted_enabled=False, budget_usd=1,
            project_id=pid_,
        )  # fmt: skip

    app.dependency_overrides[chat_api.get_chat_factory] = lambda: factory
    app.dependency_overrides[chat_api.get_chat_ledger] = lambda: DbLedgerWriter(session_factory)
    before = session_factory.kw["bind"].pool.checkedout()
    r = client.post(f"/api/v1/projects/{pid}/chat", json={"message": "поля?"})
    assert r.status_code == 200, r.text
    assert len(probe.checked_out) == 2
    assert all(n == before for n in probe.checked_out), probe.checked_out
