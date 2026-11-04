"""B3 #14: list_findings is a real, paginated, summarised tool (not a stub)."""

from qurylys.agents.data import FindingsView, FindingView
from qurylys.agents.testing import InMemoryAgentData
from qurylys.agents.tools import ToolRuntime


def _f(i: int, severity: str = "error", status: str = "open") -> FindingView:
    return FindingView(
        finding_id=f"f{i}",
        category="arithmetic_mismatch",
        severity=severity,
        rule_id="R1",
        status=status,
        explanation=f"расхождение {i}",
        document_id=None,
        expected="100.00",
        actual="120.00",
        affected_fields=[],
    )


def _rt(n: int = 25) -> ToolRuntime:
    items = [_f(i, "error" if i % 2 else "warning") for i in range(n)]
    view = FindingsView(
        validated=True,
        run_id="run-1",
        run_status="completed",
        total=n,
        by_severity={"error": 12, "warning": 13},
        by_status={"open": n},
        items=items,
    )
    return ToolRuntime(InMemoryAgentData("p", findings=view))


def test_returns_page_summary_and_has_more() -> None:
    ex = _rt().execute("list_findings", {"limit": 10})
    assert ex.result.status == "ok"
    d = ex.result.data
    assert len(d["items"]) == 10 and d["total_matching"] == 25 and d["has_more"] is True
    assert d["by_severity"] == {"error": 12, "warning": 13}
    assert d["items"][0]["expected"] == "100.00"


def test_pagination_and_filters() -> None:
    r = _rt()
    last = r.execute("list_findings", {"limit": 10, "offset": 20}).result.data
    assert len(last["items"]) == 5 and last["has_more"] is False
    errs = r.execute("list_findings", {"severity": "error", "limit": 20}).result.data
    assert errs["total_matching"] == 12 and {i["severity"] for i in errs["items"]} == {"error"}


def test_bad_args_are_rejected_and_nothing_found_is_explicit() -> None:
    r = _rt()
    for bad in ({"limit": 500}, {"status": "weird"}, {"offset": -1}):
        assert r.execute("list_findings", bad).trace_status == "rejected"
    none = r.execute("list_findings", {"status": "dismissed"})
    assert none.result.status == "empty"
