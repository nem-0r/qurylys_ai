"""Public persisted snapshots contain no private reasoning or unknown tool argument keys."""

import json

from qurylys.agents.history import public_snapshot
from qurylys.agents.schemas import ChatAnswer, ToolTraceEntry


def test_public_snapshot_strips_nested_unclosed_reasoning_and_unknown_trace_arguments():
    original = ChatAnswer(
        conversation_id="session",
        model="scripted",
        answer="<think>HIDDEN<think>NESTED</think>STILL_HIDDEN</think>Visible<analysis>UNCLOSED",
        tool_trace=[
            ToolTraceEntry(
                tool="search_documents",
                args={
                    "query": "Public <reasoning>PRIVATE</reasoning>query",
                    "authorization": "SECRET",
                    "chain_of_thought": "PRIVATE",
                },
                status="rejected",
                duration_ms=1,
                result_summary="<analysis>HIDDEN</analysis>Result",
            )
        ],
    )
    snapshot = public_snapshot(original)
    assert snapshot.answer == "Visible"
    assert snapshot.tool_trace[0].args == {}
    assert snapshot.tool_trace[0].result_summary == "Result"
    text = snapshot.model_dump_json()
    assert "HIDDEN" not in text and "PRIVATE" not in text and "SECRET" not in text
    assert "HIDDEN" in original.answer  # original model/public input object is untouched


def test_large_snapshot_is_bounded_without_mutating_the_original():
    entry = ToolTraceEntry(
        tool="unknown",
        args={"secret": "қ" * 32000},
        status="rejected",
        duration_ms=0,
        result_summary="қ" * 10000,
    )
    original = ChatAnswer(
        conversation_id="session",
        model="scripted",
        answer="қ" * 32000,
        tool_trace=[entry] * 20,
        warnings=["қ" * 32000] * 100,
    )
    snapshot = public_snapshot(original)
    assert len(json.dumps(snapshot.model_dump(mode="json"), ensure_ascii=False).encode()) < 200_000
    assert "public_snapshot_truncated" in snapshot.warnings
    assert all(item.args == {} for item in snapshot.tool_trace)
    assert len(original.tool_trace) == 20 and len(original.answer) == 32000


def test_valid_tool_arguments_keep_public_text_but_nested_invalid_arguments_are_not_stored():
    result = public_snapshot(
        ChatAnswer(
            conversation_id="c",
            model="m",
            answer="Visible",
            tool_trace=[
                ToolTraceEntry(
                    tool="search_documents",
                    args={"query": "Public<analysis>SECRET</analysis>query"},
                    status="ok",
                    duration_ms=0,
                    result_summary="ok",
                ),
                ToolTraceEntry(
                    tool="search_documents",
                    args={"query": {"api_key": "SECRET"}},
                    status="rejected",
                    duration_ms=0,
                    result_summary="bad args",
                ),
            ],
        )
    )
    assert result.tool_trace[0].args == {"query": "Publicquery"}
    assert result.tool_trace[1].args == {}
    assert "SECRET" not in result.model_dump_json()
