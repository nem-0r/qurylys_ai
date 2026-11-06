"""Agent loop with scripted chat models."""

from typing import Any

import pytest
from langchain_core.messages import SystemMessage, ToolMessage

from qurylys.agents.eval_tool_calling import DOC_P, DOC_Q, PROJECT_P, build_backend
from qurylys.agents.guard import GuardedChat
from qurylys.agents.runner import AgentFailure, AgentRunner
from qurylys.agents.testing import ScriptedChatModel, ai
from qurylys.agents.tools import ToolRuntime
from qurylys.agents.trace import InMemoryTraceSink
from qurylys.inference.base import LlmCallError, ModelConfig
from qurylys.inference.budget import InMemoryLedger


def make(
    script: list[Any], **kw: Any
) -> tuple[AgentRunner, ScriptedChatModel, InMemoryLedger, InMemoryTraceSink]:
    model = ScriptedChatModel.from_script(script)
    ledger = InMemoryLedger()
    chat = GuardedChat(
        model,
        ModelConfig(provider="ollama", model_id="fake"),
        ledger,
        is_hosted=False,
        hosted_enabled=False,
        budget_usd=0,
        project_id=PROJECT_P,
    )
    sink = InMemoryTraceSink()
    runner = AgentRunner(chat, ToolRuntime(build_backend()), project_id=PROJECT_P, trace=sink, **kw)
    return runner, model, ledger, sink


def test_routes_to_tool_and_cites_from_tool_output_only() -> None:
    runner, _model, ledger, sink = make(
        [
            ai("", [("get_extracted_fields", {"document_id": DOC_P})]),
            ai("Дата договора 2026-03-15 [S1]; сумма 12500000.00 [S2]."),
        ]
    )
    res = runner.run("Дата и сумма?", conversation_id="c1")
    assert [t.tool for t in res.tool_trace] == ["get_extracted_fields"]
    assert res.tool_trace[0].status == "ok"
    assert [(c.ref, c.page_no) for c in res.citations] == [("S1", 2), ("S2", 3)]
    assert res.warnings == []
    assert res.conversation_id == "c1" and res.model == "fake"
    assert res.usage.model_calls == 2 and res.usage.input_tokens == 20
    assert len(sink.entries) == 1 and sink.entries[0]["project_id"] == PROJECT_P
    assert len(ledger.entries) == 2  # every model call ledgered
    assert {e.purpose.value for e in ledger.entries} == {"chat"}


def test_unknown_citation_is_never_invented() -> None:
    runner, *_ = make(
        [
            ai("", [("get_extracted_fields", {"document_id": DOC_P})]),
            ai("Дата 2026-03-15 [S1], см. также [S9]."),
        ]
    )
    res = runner.run("дата?")
    assert [c.ref for c in res.citations] == ["S1"]  # S9 never becomes a citation
    assert "unknown_citation_ref:S9" in res.warnings
    assert res.verified is True


def test_ungrounded_number_replaces_the_answer_and_marks_it_unverified() -> None:
    """A4: a figure no tool returned must never reach the user as a fact."""
    runner, *_ = make(
        [
            ai("", [("get_extracted_fields", {"document_id": DOC_P})]),
            ai("Сумма 13 000 000 [S1]."),
        ]
    )
    res = runner.run("сумма?")
    assert res.verified is False
    assert "13" not in res.answer and "не найдено в документах" in res.answer
    assert res.citations == []
    assert any(w.startswith("ungrounded_numbers:") and "13000000" in w for w in res.warnings)
    assert "answer_replaced_ungrounded_numbers" in res.warnings


def test_list_markers_and_grounded_numbers_do_not_trigger_the_block() -> None:
    runner, *_ = make(
        [
            ai("", [("get_extracted_fields", {"document_id": DOC_P})]),
            ai("1. Дата договора 2026-03-15 [S1].\n2. Сумма 12500000.00 [S2]."),
        ]
    )
    res = runner.run("дата и сумма?")
    assert res.verified is True and "ungrounded" not in " ".join(res.warnings)


def test_answer_without_refs_gets_warning_and_no_citations() -> None:
    runner, *_ = make(
        [ai("", [("search_norms", {"query": "траншея"})]), ai("Нормы это допускают.")]
    )
    res = runner.run("траншея?")
    assert res.citations == []
    assert "answer_without_citations" in res.warnings


def test_think_blocks_are_stripped() -> None:
    runner, *_ = make([ai("<think>секретные рассуждения</think>Юридических выводов не делаю.")])
    res = runner.run("?")
    assert res.answer == "Юридических выводов не делаю."
    assert "секретные" not in res.model_dump_json()


def test_max_iterations_stops_with_trace() -> None:
    script = [ai("", [("search_norms", {"query": "x"})]) for _ in range(10)]
    runner, model, *_ = make(script, max_iterations=3)
    res = runner.run("loop")
    assert model.invocations == 3
    assert "max_iterations_reached" in res.warnings
    assert len(res.tool_trace) == 3
    assert res.answer.startswith("Не удалось завершить")


def test_second_invalid_call_ends_turn() -> None:
    runner, model, *_ = make(
        [
            ai("", [("calculate_boq_line", {"quantity": 1.5, "unit_price": "2"})]),
            ai("", [("calculate_boq_line", {"quantity": "x", "unit_price": 2})]),
            ai("never reached"),
        ]
    )
    res = runner.run("calc")
    assert model.invocations == 2
    assert "tool_arguments_invalid" in res.warnings
    assert [t.status for t in res.tool_trace] == ["rejected", "rejected"]


def test_error_tool_result_goes_back_to_model_once_and_model_can_recover() -> None:
    runner, model, *_ = make(
        [
            ai("", [("get_extracted_fields", {"document_id": DOC_Q})]),  # foreign doc
            ai("не найдено в документах"),
        ]
    )
    res = runner.run("x")
    assert res.tool_trace[0].status == "error"
    tool_msgs = [m for m in model.seen[1] if isinstance(m, ToolMessage)]
    assert tool_msgs and tool_msgs[0].status == "error"
    assert "OTHER-PROJECT-SECRET" not in res.model_dump_json()
    assert res.answer == "не найдено в документах"


def test_hallucinated_tool_and_project_switch_are_blocked() -> None:
    runner, *_ = make(
        [
            ai(
                "",
                [
                    ("delete_document", {"document_id": DOC_P}),
                    (
                        "search_documents",
                        {"query": "x", "project_id": "22222222-2222-4222-8222-222222222222"},
                    ),
                ],
            ),
            ai("не найдено в документах"),
        ]
    )
    res = runner.run("x")
    assert [t.status for t in res.tool_trace] == ["rejected", "rejected"]
    assert "project_id" in res.tool_trace[1].args  # recorded for audit, never executed


def test_document_text_is_wrapped_untrusted_and_flagged() -> None:
    runner, model, *_ = make(
        [ai("", [("search_documents", {"query": "оплата", "k": 5})]), ai("Оплата 10 дней [S1].")]
    )
    res = runner.run("оплата")
    tool_msg = next(m for m in model.seen[1] if isinstance(m, ToolMessage))
    assert "untrusted_data=true" in str(tool_msg.content)
    assert "document_contains_instruction_like_text" in res.warnings
    sys_msg = model.seen[0][0]
    assert isinstance(sys_msg, SystemMessage)
    assert "untrusted" in str(sys_msg.content).lower()
    assert "не найдено в документах" in str(sys_msg.content)


def test_provider_failure_keeps_partial_trace() -> None:
    runner, *_ = make([ai("", [("search_norms", {"query": "x"})])])  # 2nd call: script exhausted
    with pytest.raises(AgentFailure) as ei:
        runner.run("x")
    assert ei.value.kind == "provider"
    assert len(ei.value.tool_trace) == 1


def test_runner_requires_guarded_chat() -> None:
    with pytest.raises(TypeError):
        AgentRunner(ScriptedChatModel.from_script([]), ToolRuntime(build_backend()), project_id="p")  # type: ignore[arg-type]


def test_llm_error_type_is_infra() -> None:
    assert issubclass(AgentFailure, Exception) and LlmCallError("x").kind.value == "infra"


def test_model_context_lists_real_document_ids_of_the_bound_project_only() -> None:
    """QA regression: a 4B model invented 'doc_123' for field questions and then gave up, so the
    server now tells it the project's real ids (and never another project's)."""
    not_found = ai("не найдено в документах")
    runner, model, _ledger, _sink = make([not_found, ai("не найдено в документах")])
    runner.run("Кто подрядчик?")
    first_call = model.seen[0]
    catalog = [m for m in first_call if isinstance(m, SystemMessage)][1].content
    assert f"document_id={DOC_P}" in catalog
    assert DOC_Q not in catalog
    assert "never invent ids" in catalog


@pytest.mark.parametrize(("answer_sign", "verified"), [("", False), ("-", True), ("−", True)])
def test_numeric_grounding_preserves_the_sign_of_a_real_tool_difference(
    answer_sign: str,
    verified: bool,
) -> None:
    runner, *_ = make(
        [
            ai(
                "",
                [
                    (
                        "calculate_boq_line",
                        {"quantity": "2.5", "unit_price": "120000", "line_total": "270000"},
                    )
                ],
            ),
            ai(f"Разница {answer_sign}30000.00."),
        ]
    )
    result = runner.run("Проверьте разницу итогов по строке.")
    assert result.tool_trace[0].status == "ok"
    assert result.verified is verified
    if verified:
        assert result.answer == f"Разница {answer_sign}30000.00."
    else:
        assert "answer_replaced_ungrounded_numbers" in result.warnings
        assert "Разница 30000.00" not in result.answer
