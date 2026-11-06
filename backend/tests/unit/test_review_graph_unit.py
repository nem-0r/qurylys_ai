"""Review graph with MemorySaver and an in-memory backend (no database)."""

from __future__ import annotations

import uuid
from collections import Counter
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from qurylys.agents.guard import GuardedChat
from qurylys.agents.review_graph import build_memory_runtime, build_review_graph
from qurylys.agents.review_graph.start import run_start
from qurylys.agents.testing import ScriptedChatModel, ai
from qurylys.api.errors import install_error_handlers
from qurylys.api.v1 import reviews
from qurylys.db.session import get_db
from qurylys.inference.base import ModelConfig
from qurylys.inference.budget import InMemoryLedger

PROJECT = str(uuid.uuid4())


def finding(
    key: str, category: str = "arithmetic_mismatch", severity: str = "error"
) -> dict[str, Any]:
    return {
        "subject_key": key, "rule_id": f"x.{key}", "category": category, "severity": severity,
        "explanation": f"problem {key} 15", "expected": "300", "actual": "330", "details": {},
        "evidence": [{"document_id": "d", "page_no": 1, "bbox": [1, 2, 3, 4], "text": "330 15"}],
        "affected_fields": [], "affected_lines": [], "field_ids": ["fld-" + key],
        "document_id": "d", "status": "open", "version": 1,
    }  # fmt: skip


class FakeBackend:
    """Statuses live in a dict; every run re-issues ids (like the real service)."""

    def __init__(self, findings: list[dict[str, Any]], run_status: str = "completed") -> None:
        self.f = {x["subject_key"]: dict(x) for x in findings}
        self.runs = 0
        self.run_status = run_status
        self.applied: list[tuple[str, str]] = []

    def _id(self, key: str) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{key}@run{self.runs}"))

    def load_project_data(self, project_id: str) -> dict[str, Any]:
        return {"boq_lines": 3}

    def run_checks(self, project_id: str) -> dict[str, Any]:
        self.runs += 1
        for k, v in self.f.items():
            v["id"] = self._id(k)
        return {"run_id": f"run{self.runs}", "status": self.run_status, "error": None, "counts": {}}

    def review_queue(self, project_id: str, severities: frozenset[str]) -> list[dict[str, Any]]:
        return [
            dict(v)
            for v in self.f.values()
            if v["status"] == "open" and v["severity"] in severities
        ]

    def snapshot(self, project_id: str) -> dict[str, Any]:
        vals = list(self.f.values())
        return {
            "run_id": f"run{self.runs}",
            "total": len(vals),
            "by_status": dict(Counter(v["status"] for v in vals)),
            "by_category": dict(Counter(v["category"] for v in vals)),
            "remaining_open": [
                {"id": v["id"], "subject_key": v["subject_key"]}
                for v in vals
                if v["status"] == "open"
            ],
        }

    def apply_decision(
        self, project_id: str, fnd: dict[str, Any], d: dict[str, Any]
    ) -> dict[str, Any]:
        cur = self.f[fnd["subject_key"]]
        if d["expected_version"] != cur["version"]:
            return {
                "outcome": "rejected",
                "problem": {"status": 409, "slug": "finding-conflict", "detail": "stale"},
            }
        cur["status"] = {
            "confirm": "confirmed",
            "dismiss": "dismissed",
            "correct": "resolved_by_correction",
        }[d["decision"]]
        cur["version"] += 1
        self.applied.append((fnd["subject_key"], d["decision"]))
        return {"outcome": "applied", "problem": None}


def cfg() -> dict[str, Any]:
    return {"configurable": {"thread_id": str(uuid.uuid4())}}


def start(graph: Any, c: dict[str, Any]) -> dict[str, Any]:
    return graph.invoke(
        {"session_id": c["configurable"]["thread_id"], "project_id": PROJECT, "decisions": []}, c
    )  # type: ignore[no-any-return]


def decide(
    graph: Any, c: dict[str, Any], fid: str, decision: str = "confirm", version: int = 1, **kw: Any
) -> dict[str, Any]:
    body = {
        "decision": decision,
        "finding_id": fid,
        "expected_version": version,
        "reviewer": "ann",
        **kw,
    }
    return graph.invoke(Command(resume=body), c)  # type: ignore[no-any-return]


def pending(out: dict[str, Any]) -> dict[str, Any]:
    return out["__interrupt__"][0].value  # type: ignore[no-any-return]


def test_topology() -> None:
    g = build_review_graph(FakeBackend([]), MemorySaver())
    nodes = set(g.get_graph().nodes)
    assert {"load_project_data", "run_deterministic_checks", "collect_unresolved",
            "targeted_model_analysis", "human_review", "apply_decision", "revalidate",
            "generate_report"} <= nodes  # fmt: skip
    edges = {(e.source, e.target) for e in g.get_graph().edges}
    assert ("__start__", "load_project_data") in edges
    assert ("revalidate", "collect_unresolved") in edges
    assert ("generate_report", "__end__") in edges
    assert ("collect_unresolved", "generate_report") in edges


def test_no_findings_goes_straight_to_report() -> None:
    g = build_review_graph(FakeBackend([]), MemorySaver())
    c = cfg()
    out = start(g, c)
    assert "__interrupt__" not in out
    assert out["report"]["counts"]["total"] == 0 and out["report"]["decisions"] == []
    assert out["report"]["complete"] is True and g.get_state(c).next == ()


def test_info_findings_are_not_queued() -> None:
    g = build_review_graph(FakeBackend([finding("a", severity="info")]), MemorySaver())
    assert "__interrupt__" not in start(g, cfg())


def test_interrupt_payload_shape_one_finding_per_interrupt() -> None:
    g = build_review_graph(
        FakeBackend([finding("a"), finding("b", severity="warning")]), MemorySaver()
    )
    c = cfg()
    p = pending(start(g, c))
    assert p["type"] == "finding_review" and p["session_id"] == c["configurable"]["thread_id"]
    assert p["finding"]["subject_key"] == "a" and p["finding"]["version"] == 1  # error first
    assert "evidence" not in p["finding"] and p["evidence"][0]["bbox"] == [1, 2, 3, 4]
    assert (
        p["suggested_action"]["decision"] == "correct" and p["suggested_action"]["source"] == "rule"
    )
    assert p["allowed_decisions"] == ["confirm", "dismiss", "correct"]
    assert p["model_suggestion"] is None
    assert p["progress"] == {"decisions_made": 0, "open_in_queue": 2}


def test_resume_applies_decision_and_loops_until_done() -> None:
    be = FakeBackend([finding("a"), finding("b", severity="warning")])
    g = build_review_graph(be, MemorySaver())
    c = cfg()
    p1 = pending(start(g, c))
    out = decide(g, c, p1["finding"]["id"], "confirm", comment="ok")
    p2 = pending(out)
    assert (
        p2["finding"]["subject_key"] == "b" and p2["finding"]["id"] == be._id("b") and be.runs == 1
    )  # status-only: current queue, no new validation run
    out = decide(g, c, p2["finding"]["id"], "correct", corrected_value="300")
    assert "__interrupt__" not in out
    rep = out["report"]
    assert be.applied == [("a", "confirm"), ("b", "correct")] and be.runs == 2
    assert [d["decision"] for d in rep["decisions"]] == ["confirm", "correct"]
    d0 = rep["decisions"][0]
    assert (
        d0["actor"] == "ann"
        and d0["comment"] == "ok"
        and d0["decided_at"]
        and d0["outcome"] == "applied"
    )
    assert rep["counts"]["by_status"] == {"confirmed": 1, "resolved_by_correction": 1}
    assert rep["remaining_open"] == [] and rep["decision_counts"] == {"confirm": 1, "correct": 1}


def test_rejected_decision_represents_the_same_item() -> None:
    be = FakeBackend([finding("a")])
    g = build_review_graph(be, MemorySaver())
    c = cfg()
    p = pending(start(g, c))
    out = decide(g, c, p["finding"]["id"], "dismiss", version=7)  # stale
    assert pending(out)["finding"]["subject_key"] == "a"  # session not wedged
    st = g.get_state(c).values["decisions"]
    assert st[0]["outcome"] == "rejected" and st[0]["problem"]["status"] == 409
    out = decide(g, c, pending(out)["finding"]["id"], "dismiss")
    assert out["report"]["counts"]["by_status"] == {"dismissed": 1}


def test_failed_validation_run_is_reported_not_swallowed() -> None:
    g = build_review_graph(FakeBackend([finding("a")], run_status="failed"), MemorySaver())
    out = start(g, cfg())
    assert out["report"]["complete"] is False and out["report"]["validation_status"] == "failed"


def test_decision_cap_truncates_visibly() -> None:
    g = build_review_graph(
        FakeBackend([finding("a"), finding("b")]), MemorySaver(), max_decisions=1
    )
    c = cfg()
    out = decide(g, c, pending(start(g, c))["finding"]["id"])
    assert out["report"]["truncated"] is True and len(out["report"]["remaining_open"]) == 1


# ------------------------------------------------------------------ model node


def guarded(script: list[Any]) -> tuple[GuardedChat, ScriptedChatModel]:
    m = ScriptedChatModel.from_script(script)
    chat = GuardedChat(
        m, ModelConfig(provider="ollama", model_id="local-x"), InMemoryLedger(),
        is_hosted=False, hosted_enabled=False, budget_usd=1.0, project_id=PROJECT,
    )  # fmt: skip
    return chat, m


def test_model_node_skipped_when_no_model() -> None:
    g = build_review_graph(
        FakeBackend([finding("a", "requires_review")]), MemorySaver(), chat_provider=lambda _p: None
    )
    c = cfg()
    p = pending(start(g, c))
    assert p["model_suggestion"] is None and g.get_state(c).values.get("suggestions", {}) == {}


def test_model_not_called_for_arithmetic_category() -> None:
    chat, model = guarded([ai("should not be used")])
    g = build_review_graph(
        FakeBackend([finding("a", "arithmetic_mismatch")]),
        MemorySaver(),
        chat_provider=lambda _p: chat,
    )
    start(g, cfg())
    assert model.invocations == 0 and chat.calls == 0


def test_model_suggestion_is_labelled_cited_and_never_applied() -> None:
    chat, model = guarded([ai("Check the number against the stamp [E1] and [E9].")])
    be = FakeBackend([finding("a", "requires_review")])
    g = build_review_graph(be, MemorySaver(), chat_provider=lambda _p: chat)
    c = cfg()
    out = start(g, c)
    sug = pending(out)["model_suggestion"]
    assert sug["label"] == "model_assisted" and sug["applied"] is False and sug["status"] == "ok"
    assert [x["ref"] for x in sug["citations"]] == ["E1"]  # unknown E9 dropped
    assert model.invocations == 1 and be.applied == []  # nothing applied automatically
    out = decide(g, c, pending(out)["finding"]["id"], "dismiss")
    rep = out["report"]
    assert model.invocations == 1  # not re-run on resume
    assert rep["model_assisted_suggestions"][0]["label"] == "model_assisted"
    assert rep["decisions"][0]["model_suggestion_shown"] is True
    assert be.applied == [("a", "dismiss")]  # only the human's decision


def test_model_answer_with_ungrounded_number_is_discarded() -> None:
    chat, _ = guarded([ai("The total should be 987654 [E1].")])
    g = build_review_graph(
        FakeBackend([finding("a", "requires_review")]), MemorySaver(), chat_provider=lambda _p: chat
    )
    c = cfg()
    p = pending(start(g, c))
    assert p["model_suggestion"] is None
    assert g.get_state(c).values["suggestions"]["a"]["reason"] == "ungrounded_numbers"


def test_model_failure_does_not_break_the_session() -> None:
    chat, _ = guarded([])  # exhausted script -> provider error
    g = build_review_graph(
        FakeBackend([finding("a", "requires_review")]), MemorySaver(), chat_provider=lambda _p: chat
    )
    c = cfg()
    assert pending(start(g, c))["model_suggestion"] is None
    assert g.get_state(c).values["suggestions"]["a"]["status"] == "error"


# ------------------------------------------------------------------ API (memory runtime)


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, FakeBackend]:
    be = FakeBackend([finding("a"), finding("b", severity="warning")])
    rt = build_memory_runtime(be, MemorySaver())
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(reviews.router, prefix="/api/v1")
    app.dependency_overrides[reviews.get_review_runtime] = lambda: rt
    app.dependency_overrides[reviews.get_start_dispatcher] = lambda: (
        lambda sid: run_start(rt, str(sid)) and None
    )
    app.dependency_overrides[get_db] = lambda: None
    monkeypatch.setattr(reviews, "get_project_or_404", lambda db, pid: None)
    return TestClient(app), be


def resume(client: TestClient, sid: str, fid: str, **kw: Any) -> Any:
    body = {"decision": "confirm", "finding_id": fid, "expected_version": 1, **kw}
    return client.post(f"/api/v1/reviews/{sid}/resume", json=body)


def test_api_flow_and_problem_json(api: tuple[TestClient, FakeBackend]) -> None:
    client, _ = api
    r = client.post(f"/api/v1/projects/{PROJECT}/reviews")
    assert r.status_code == 202
    s = r.json()
    sid, fid = s["session_id"], s["pending"]["finding"]["id"]
    assert s["status"] == "pending_decision" and r.headers["Location"].endswith(sid)
    assert client.get(f"/api/v1/reviews/{sid}").json()["pending"]["finding"]["id"] == fid

    wrong = resume(client, sid, str(uuid.uuid4()))
    assert wrong.status_code == 409
    assert wrong.headers["content-type"].startswith("application/problem+json")
    assert wrong.json()["pending_finding_id"] == fid
    assert resume(client, sid, fid, decision="correct").status_code == 422  # no corrected_value
    assert client.get(f"/api/v1/reviews/{uuid.uuid4()}").status_code == 404

    stale = resume(client, sid, fid, expected_version=9)
    assert stale.status_code == 409 and stale.json()["type"].endswith("finding-conflict")
    ok = resume(client, sid, fid, reviewer="ann", comment="c")
    assert ok.status_code == 200 and ok.json()["status"] == "pending_decision"
    assert [d["outcome"] for d in ok.json()["history"]] == ["rejected", "applied"]
    fid2 = ok.json()["pending"]["finding"]["id"]
    assert resume(client, sid, fid).status_code == 409  # the old item is no longer pending
    done = resume(client, sid, fid2, decision="dismiss")
    assert done.json()["status"] == "completed" and done.json()["report"]["decision_counts"]
    assert resume(client, sid, fid2).status_code == 409  # nothing pending any more


@pytest.mark.parametrize("decision", ["confirm", "dismiss"])
def test_status_only_decisions_refresh_report_without_revalidating(decision: str) -> None:
    be = FakeBackend([finding("a"), finding("b")])
    g = build_review_graph(be, MemorySaver())
    c = cfg()
    first = pending(start(g, c))
    second = pending(decide(g, c, first["finding"]["id"], decision))
    assert second["finding"]["subject_key"] == "b" and be.runs == 1
    out = decide(g, c, second["finding"]["id"], decision)
    assert be.runs == 1
    assert out["report"]["counts"]["by_status"] == {
        "confirmed" if decision == "confirm" else "dismissed": 2
    }
    assert out["report"]["remaining_open"] == []


# ------------------------------------------------------------------ async start (BP-08 / N-02)


class SlowBackend(FakeBackend):
    def __init__(self, *a: Any, delay: float = 1.5, fail: bool = False, **k: Any) -> None:
        super().__init__(*a, **k)
        self.delay, self.fail = delay, fail

    def run_checks(self, project_id: str) -> dict[str, Any]:
        import time

        time.sleep(self.delay)
        if self.fail:
            raise RuntimeError("boom")
        return super().run_checks(project_id)


def async_api(
    monkeypatch: pytest.MonkeyPatch, be: FakeBackend
) -> tuple[TestClient, Any, list[uuid.UUID]]:
    rt = build_memory_runtime(be, MemorySaver())
    queued: list[uuid.UUID] = []
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(reviews.router, prefix="/api/v1")
    app.dependency_overrides[reviews.get_review_runtime] = lambda: rt
    app.dependency_overrides[reviews.get_start_dispatcher] = lambda: queued.append
    app.dependency_overrides[get_db] = lambda: None
    monkeypatch.setattr(reviews, "get_project_or_404", lambda db, pid: None)
    return TestClient(app), rt, queued


def test_start_returns_fast_then_poll_sees_pending(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    client, rt, queued = async_api(monkeypatch, SlowBackend([finding("a")], delay=1.5))
    t0 = time.monotonic()
    r = client.post(f"/api/v1/projects/{PROJECT}/reviews")
    assert time.monotonic() - t0 < 1.0  # the slow graph has not run in the request
    assert r.status_code == 202
    body = r.json()
    sid = body["session_id"]
    assert body["status"] == "starting" and body["pending"] is None and body["resumable"] is False
    assert body["progress"]["stage"] == "load_project_data"
    assert queued == [uuid.UUID(sid)]
    assert client.get(f"/api/v1/reviews/{sid}").json()["status"] == "starting"
    # resume is refused while starting
    assert client.post(
        f"/api/v1/reviews/{sid}/resume",
        json={"decision": "confirm", "finding_id": str(uuid.uuid4()), "expected_version": 1},
    ).status_code == 409  # fmt: skip

    assert run_start(rt, sid) == "done"  # what the Celery task does
    got = client.get(f"/api/v1/reviews/{sid}").json()
    assert got["status"] == "pending_decision" and got["pending"]["finding"]["subject_key"] == "a"
    assert got["progress"]["stage"] == "human_review"
    assert run_start(rt, sid) == "noop"  # redelivery is harmless


def test_start_is_idempotent_with_key(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _, queued = async_api(monkeypatch, FakeBackend([finding("a")]))
    url = f"/api/v1/projects/{PROJECT}/reviews"
    a = client.post(url, headers={"Idempotency-Key": "k1"}).json()
    b = client.post(url, headers={"Idempotency-Key": "k1"}).json()
    c = client.post(url, headers={"Idempotency-Key": "k2"}).json()
    assert a["session_id"] == b["session_id"] != c["session_id"]
    assert len(queued) == 2  # the replay did not enqueue again


def test_start_failure_is_reported_and_recoverable(monkeypatch: pytest.MonkeyPatch) -> None:
    be = SlowBackend([finding("a")], delay=0, fail=True)
    client, rt, _ = async_api(monkeypatch, be)
    sid = client.post(f"/api/v1/projects/{PROJECT}/reviews").json()["session_id"]
    assert run_start(rt, sid) == "failed"
    got = client.get(f"/api/v1/reviews/{sid}").json()
    assert got["status"] == "failed" and "boom" in got["error"] and got["resumable"] is True
    assert got["progress"]["stage"] == "run_deterministic_checks"  # did not skip the failed node

    be.fail = False
    rec = client.post(f"/api/v1/reviews/{sid}/recover")
    assert rec.status_code == 200 and rec.json()["status"] == "pending_decision"
    assert rec.json()["error"] is None


def test_enqueue_failure_marks_session_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _rt, _ = async_api(monkeypatch, FakeBackend([finding("a")]))

    def broken() -> Any:
        def dispatch(_sid: uuid.UUID) -> None:
            raise ConnectionError("broker down")

        return dispatch

    client.app.dependency_overrides[reviews.get_start_dispatcher] = broken  # type: ignore[attr-defined]
    r = client.post(f"/api/v1/projects/{PROJECT}/reviews")
    assert r.status_code == 202 and r.json()["status"] == "failed"
    sid = r.json()["session_id"]
    assert client.post(f"/api/v1/reviews/{sid}/recover").json()["status"] == "pending_decision"
