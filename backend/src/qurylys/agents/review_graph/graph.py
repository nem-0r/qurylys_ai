"""Human-in-the-loop review graph (BP-08).

Why LangGraph (and not a function): the workflow needs (1) explicit typed state that survives
process restarts, (2) conditional edges (nothing to review -> report; model allowed -> analysis),
(3) a durable pause waiting for a person, and (4) a loop (decide -> revalidate -> next item). That
is exactly checkpointer + ``interrupt()`` + ``Command(resume=...)``. Single-shot work stays plain
code (ADR-007).

    START -> load_project_data -> run_deterministic_checks -> collect_unresolved
    collect_unresolved -> generate_report                     (nothing open / failed run / cap)
                       -> targeted_model_analysis -> human_review   (model configured + allowed)
                       -> human_review                              (otherwise)
    human_review -> apply_decision -> revalidate -> collect_unresolved   (loop)
                                   -> collect_unresolved                  (status-only / rejected)
    generate_report -> END

Nodes
- load_project_data: loads documents, current (review-applied) fields and BoQ lines through the
  validation service; stores only counts in state (no payloads in checkpoints).
- run_deterministic_checks: the only place numbers are judged: validation service, Decimal rules.
  Never an LLM. A failed run is surfaced in the report, not treated as "no findings".
- collect_unresolved: open findings of the latest run (severity filter) -> queue; the head is
  ``current``. One finding per interrupt.
- targeted_model_analysis: optional; only with a configured GuardedChat and an eligible category
  (never arithmetic). Produces a labelled suggestion with evidence citations; never applied.
- human_review: ``interrupt(payload)``. Kept free of side effects: LangGraph re-executes the node
  from its first line on resume.
- apply_decision: PATCH-equivalent service calls (confirm/dismiss with comment, or append-only
  field correction). A refused decision (stale version, superseded finding) is recorded as
  ``rejected`` and the same item is presented again, so the session never wedges.
- revalidate: re-runs deterministic checks only after a correction, which closes its finding
  (resolved_by_correction), dismissed findings with unchanged operands stay dismissed.
- generate_report: structured JSON: counts, decisions log (actor + timestamp), remaining open,
  model-assisted suggestions labelled as such.

Persistence: checkpointer is injected (``PostgresSaver`` in production, ``MemorySaver`` in unit
tests); ``thread_id`` = review session id.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from qurylys.agents.guard import GuardedChat
from qurylys.agents.review_graph import model_analysis
from qurylys.agents.review_graph.backend import ReviewBackend
from qurylys.agents.review_graph.report import build_report
from qurylys.agents.review_graph.state import DECISIONS, ReviewState

ChatProvider = Callable[[str], GuardedChat | None]  # project_id -> chat (None: no model)
DEFAULT_SEVERITIES = frozenset({"error", "warning"})
MAX_DECISIONS = 500


def _now() -> datetime:
    return datetime.now(UTC)


def suggested_action(f: dict[str, Any]) -> dict[str, Any]:
    """Deterministic hint (not a model): a proposal the reviewer is free to ignore."""
    if len(f.get("field_ids", [])) == 1 and f.get("expected") is not None:
        return {
            "decision": "correct",
            "corrected_value": f["expected"],
            "reason": "rule-derived: the rule expected this value for the linked field",
            "source": "rule",
        }
    return {"decision": "confirm", "reason": "rule-derived: review the evidence", "source": "rule"}


def build_review_graph(
    backend: ReviewBackend,
    checkpointer: BaseCheckpointSaver[Any] | None,
    *,
    chat_provider: ChatProvider | None = None,
    model_categories: frozenset[str] = model_analysis.DEFAULT_MODEL_CATEGORIES,
    severities: frozenset[str] = DEFAULT_SEVERITIES,
    max_decisions: int = MAX_DECISIONS,
    clock: Callable[[], datetime] = _now,
) -> Any:
    """Compile the graph. Returns a ``CompiledStateGraph``."""

    def chat_for(state: ReviewState) -> GuardedChat | None:
        return chat_provider(state["project_id"]) if chat_provider else None

    def load_project_data(state: ReviewState) -> dict[str, Any]:
        return {"data_summary": backend.load_project_data(state["project_id"])}

    def run_deterministic_checks(state: ReviewState) -> dict[str, Any]:
        return {"validation": backend.run_checks(state["project_id"])}

    def collect_unresolved(state: ReviewState) -> dict[str, Any]:
        iteration = int(state.get("iteration", 0)) + 1
        if state.get("validation", {}).get("status") == "failed":
            return {"queue": [], "current": None, "iteration": iteration}
        if len(state.get("decisions", [])) >= max_decisions:
            return {"queue": [], "current": None, "iteration": iteration, "truncated": True}
        queue = backend.review_queue(state["project_id"], severities)
        return {"queue": queue, "current": queue[0] if queue else None, "iteration": iteration}

    def route_after_collect(
        state: ReviewState,
    ) -> Literal["generate_report", "targeted_model_analysis", "human_review"]:
        cur = state.get("current")
        if cur is None:
            return "generate_report"
        if (
            cur["category"] in model_categories
            and cur["subject_key"] not in state.get("suggestions", {})
            and chat_for(state) is not None
        ):
            return "targeted_model_analysis"
        return "human_review"

    def targeted_model_analysis(state: ReviewState) -> dict[str, Any]:
        cur = state["current"]
        chat = chat_for(state)
        if cur is None or chat is None:  # defensive: routing already excludes this
            return {}
        return {
            "suggestions": {
                **state.get("suggestions", {}),
                cur["subject_key"]: model_analysis.analyse(chat, cur),
            }
        }

    def human_review(state: ReviewState) -> dict[str, Any]:
        cur = state["current"]
        assert cur is not None
        sug = state.get("suggestions", {}).get(cur["subject_key"])
        payload = {
            "type": "finding_review",
            "session_id": state["session_id"],
            "finding": {k: v for k, v in cur.items() if k != "evidence"},
            "evidence": cur.get("evidence", []),
            "suggested_action": suggested_action(cur),
            "model_suggestion": sug if sug and sug.get("status") == "ok" else None,
            "allowed_decisions": list(DECISIONS),
            "progress": {
                "decisions_made": len(state.get("decisions", [])),
                "open_in_queue": len(state.get("queue", [])),
            },
        }
        raw = interrupt(payload)  # resumed value; nothing above may have side effects
        return {
            "phase": "active",
            "pending_decision": {**dict(raw), "decided_at": clock().isoformat()},
        }

    def apply_decision(state: ReviewState) -> dict[str, Any]:
        cur = state["current"]
        d = state["pending_decision"]
        assert cur is not None and d is not None
        if d.get("finding_id") != cur["id"] or d.get("decision") not in DECISIONS:
            result: dict[str, Any] = {
                "outcome": "rejected",
                "problem": {
                    "status": 409,
                    "slug": "not-pending",
                    "detail": "Decision does not target the pending finding",
                },
            }
        else:
            result = backend.apply_decision(state["project_id"], cur, d)
        sug = state.get("suggestions", {}).get(cur["subject_key"])
        entry = {
            "seq": len(state.get("decisions", [])) + 1,
            "finding_id": d.get("finding_id"),
            "subject_key": cur["subject_key"],
            "rule_id": cur["rule_id"],
            "category": cur["category"],
            "decision": d.get("decision"),
            "actor": d.get("reviewer") or "local",
            "decided_at": d["decided_at"],
            "comment": d.get("comment"),
            "corrected_value": d.get("corrected_value"),
            "outcome": result["outcome"],
            "problem": result["problem"],
            "model_suggestion_shown": bool(sug and sug.get("status") == "ok"),
        }
        return {"decisions": [entry], "pending_decision": None}

    def after_apply(state: ReviewState) -> Literal["revalidate", "collect_unresolved"]:
        last = state["decisions"][-1]
        # Confirm/dismiss only append a finding status event: operands are unchanged.
        # Queue/report read current statuses directly; corrections change inputs and must
        # rerun every deterministic rule, including rules linked to other findings.
        return (
            "revalidate"
            if last["outcome"] == "applied" and last["decision"] == "correct"
            else "collect_unresolved"
        )

    def revalidate(state: ReviewState) -> dict[str, Any]:
        return {"validation": backend.run_checks(state["project_id"])}

    def generate_report(state: ReviewState) -> dict[str, Any]:
        snap = backend.snapshot(state["project_id"])
        return {"report": build_report(dict(state), snap, clock().isoformat())}

    g = StateGraph(ReviewState)
    g.add_node("load_project_data", load_project_data)
    g.add_node("run_deterministic_checks", run_deterministic_checks)
    g.add_node("collect_unresolved", collect_unresolved)
    g.add_node("targeted_model_analysis", targeted_model_analysis)
    g.add_node("human_review", human_review)
    g.add_node("apply_decision", apply_decision)
    g.add_node("revalidate", revalidate)
    g.add_node("generate_report", generate_report)
    g.add_edge(START, "load_project_data")
    g.add_edge("load_project_data", "run_deterministic_checks")
    g.add_edge("run_deterministic_checks", "collect_unresolved")
    g.add_conditional_edges("collect_unresolved", route_after_collect)
    g.add_edge("targeted_model_analysis", "human_review")
    g.add_edge("human_review", "apply_decision")
    g.add_conditional_edges("apply_decision", after_apply)
    g.add_edge("revalidate", "collect_unresolved")
    g.add_edge("generate_report", END)
    return g.compile(checkpointer=checkpointer)
