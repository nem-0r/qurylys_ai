"""Typed state of the review graph. Everything in it is JSON-serializable (checkpointed)."""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

Decision = Literal["confirm", "dismiss", "correct"]
DECISIONS: tuple[str, ...] = ("confirm", "dismiss", "correct")


class ReviewState(TypedDict, total=False):
    session_id: str
    project_id: str
    data_summary: dict[str, Any]  # load_project_data output (counts only, no payloads)
    validation: dict[str, Any]  # {run_id, status, error, counts} of the latest check run
    queue: list[dict[str, Any]]  # open findings that need a human, most severe first
    current: dict[str, Any] | None  # the single finding presented to the reviewer
    suggestions: dict[str, dict[str, Any]]  # subject_key -> model-assisted suggestion
    pending_decision: dict[str, Any] | None  # resume payload awaiting apply_decision
    decisions: Annotated[list[dict[str, Any]], operator.add]  # append-only decisions log
    iteration: int
    truncated: bool  # decision cap reached: the report says so, nothing is hidden
    report: dict[str, Any] | None
    # "starting" from the seeded session until the first human decision; "active" afterwards
    phase: Literal["starting", "active"]
    start_error: str | None  # only used by the sibling "<session>:start-error" thread
