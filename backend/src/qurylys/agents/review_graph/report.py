"""Final structured report of a review session (pure function of state + DB snapshot)."""

from __future__ import annotations

from collections import Counter
from typing import Any


def build_report(
    state: dict[str, Any], snapshot: dict[str, Any], generated_at: str
) -> dict[str, Any]:
    decisions: list[dict[str, Any]] = list(state.get("decisions", []))
    applied = [d for d in decisions if d["outcome"] == "applied"]
    suggestions = state.get("suggestions", {})
    validation = state.get("validation", {})
    return {
        "session_id": state["session_id"],
        "project_id": state["project_id"],
        "generated_at": generated_at,
        "validation_run_id": snapshot.get("run_id"),
        "validation_status": validation.get("status"),
        "complete": not state.get("truncated") and validation.get("status") != "failed",
        "truncated": bool(state.get("truncated")),
        "counts": {
            "total": snapshot.get("total", 0),
            "by_status": snapshot.get("by_status", {}),
            "by_category": snapshot.get("by_category", {}),
        },
        "decision_counts": dict(Counter(d["decision"] for d in applied)),
        "decisions": decisions,
        "remaining_open": snapshot.get("remaining_open", []),
        "model_assisted_suggestions": [
            {"subject_key": key, **s} for key, s in sorted(suggestions.items())
        ],
        "notes": [
            "Findings are produced by deterministic rules; model suggestions are advisory, "
            "labelled model_assisted and were never applied automatically."
        ],
    }
