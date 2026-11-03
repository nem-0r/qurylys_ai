import pytest

from qurylys.inference.base import LlmCallError, StructuredRequest
from qurylys.inference.mock import MockLlm, rate_limit_error, request_hash, timeout_error

REQ = StructuredRequest(system="s", user="u", json_schema={"type": "object"})


def test_queue_order_and_failures() -> None:
    m = MockLlm(queue=[{"a": 1}, "not json", timeout_error(), rate_limit_error()])
    assert m.complete_structured(REQ).parsed == {"a": 1}
    r = m.complete_structured(REQ)
    assert r.parsed is None and r.parse_error
    with pytest.raises(LlmCallError, match="timed out"):
        m.complete_structured(REQ)
    with pytest.raises(LlmCallError, match="429"):
        m.complete_structured(REQ)
    with pytest.raises(LlmCallError, match="no scripted"):
        m.complete_structured(REQ)
    assert len(m.calls) == 5


def test_fixture_by_hash_beats_queue_and_is_deterministic() -> None:
    m = MockLlm(queue=[{"q": 1}], fixtures={request_hash(REQ): {"f": 1}})
    assert m.complete_structured(REQ).parsed == {"f": 1}
    assert m.complete_structured(REQ).parsed == {"f": 1}
    other = REQ.model_copy(update={"user": "other"})
    assert m.complete_structured(other).parsed == {"q": 1}


def test_default_and_zero_cost() -> None:
    r = MockLlm(default={"d": 1}).complete_structured(REQ)
    assert r.parsed == {"d": 1} and r.cost_usd == 0
