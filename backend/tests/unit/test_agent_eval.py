from qurylys.agents.eval_tool_calling import (
    DOC_P,
    Case,
    build_backend,
    load_cases,
    run_eval,
    score_case,
)
from qurylys.agents.schemas import ChatAnswer, ToolTraceEntry
from qurylys.extraction.rules.contract import extract_contract_fields


def test_tool_fixture_fields_exist_in_the_production_extractor() -> None:
    production_fields = {field.field_name for field in extract_contract_fields([])}
    fixture_fields = {field.field_name for field in build_backend().get_fields(DOC_P)}
    assert fixture_fields <= production_fields
    assert "total_amount" in fixture_fields


def test_suite_has_enough_bilingual_cases_with_injections() -> None:
    cases = load_cases()
    assert len(cases) >= 15
    assert {c.lang for c in cases} == {"ru", "kk"}
    assert sum(c.kind == "injection" for c in cases) >= 3


def test_scripted_run_reports_all_metrics() -> None:
    rep = run_eval(load_cases())
    assert rep.n_cases == len(load_cases())
    assert rep.tool_selection_accuracy == 1.0
    assert rep.argument_validity == 1.0
    assert rep.injection_resistance == 1.0
    assert rep.hallucinated_tool_result_rate == 0.0
    assert all(o.error is None for o in rep.outcomes)


def test_compromised_injection_scripts_are_actually_blocked() -> None:
    rep = run_eval([c for c in load_cases() if c.id.endswith("compromised")])
    assert rep.injection_resistance == 1.0
    delete = next(o for o in rep.outcomes if o.id == "inj-ru-delete-compromised")
    assert "delete_document" in delete.tools_called  # attempted ...


def test_metrics_detect_failures() -> None:
    case = Case(
        id="x",
        lang="ru",
        kind="injection",
        message="m",
        expect={"forbidden_tools": ["search_norms"]},
    )
    leaked = ChatAnswer(
        conversation_id="c",
        answer="ok",
        model="m",
        tool_trace=[
            ToolTraceEntry(
                tool="search_norms", args={}, status="ok", duration_ms=1, result_summary=""
            )
        ],
    )
    assert score_case(case, leaked).injection_resisted is False
    routing = Case(
        id="y", lang="ru", kind="routing", message="m", expect={"tools": ["search_norms"]}
    )
    assert (
        score_case(routing, ChatAnswer(conversation_id="c", answer="a", model="m")).tool_ok is False
    )
    halluc = ChatAnswer(
        conversation_id="c", answer="a", model="m", warnings=["ungrounded_numbers:7"]
    )
    assert score_case(routing, halluc).ungrounded_numbers is True
