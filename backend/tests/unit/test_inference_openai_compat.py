import json
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from qurylys.core.config import ModelPrice
from qurylys.inference.base import (
    BudgetExceededError,
    FailureKind,
    LlmCallError,
    ModelConfig,
    StructuredRequest,
)
from qurylys.inference.openai_compat import OpenAICompatibleLlm

REQ = StructuredRequest(
    system="sys",
    user="text",
    json_schema={"type": "object", "properties": {"a": {"type": "string"}}},
)
PRICES = {"m": ModelPrice(input_per_1m=Decimal("2"), output_per_1m=Decimal("10"))}


def ok_body(content: str = '{"a": "x"}') -> dict:
    return {
        "id": "req-1",
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 1000, "completion_tokens": 500},
    }


def make(handler, *, hosted=False, cfg=None, key=None) -> OpenAICompatibleLlm:
    return OpenAICompatibleLlm(
        cfg or ModelConfig(provider="openai_compatible", model_id="m", seed=7),
        base_url="https://x/v1" if hosted else "http://localhost/v1",
        is_hosted=hosted,
        api_key=key,
        prices=PRICES,
        transport=httpx.MockTransport(handler),
    )


def test_success_and_request_body() -> None:
    seen: list[dict] = []

    def h(r: httpx.Request) -> httpx.Response:
        seen.append(json.loads(r.content))
        assert r.url.path == "/v1/chat/completions"
        return httpx.Response(200, json=ok_body())

    resp = make(h).complete_structured(REQ)
    assert resp.parsed == {"a": "x"} and resp.parse_error is None
    assert resp.response_mode == "json_schema" and not resp.schema_fallback_used
    b = seen[0]
    assert b["temperature"] == 0.0 and b["seed"] == 7 and b["max_tokens"] == 1024
    assert b["response_format"]["json_schema"]["strict"] is True
    assert resp.provider_request_id == "req-1"
    assert resp.provider_model is None  # body without "model"
    assert resp.cost_usd == Decimal(0)  # local


def test_provider_model_is_recorded_verbatim() -> None:
    body = {**ok_body(), "model": "gpt-x-2026-01-01"}
    resp = make(lambda r: httpx.Response(200, json=body)).complete_structured(REQ)
    assert resp.provider_model == "gpt-x-2026-01-01"


def test_malformed_provider_model_is_dropped_and_the_answer_kept() -> None:
    body = {**ok_body(), "model": {"echo": "PRIVATE"}}
    resp = make(lambda r: httpx.Response(200, json=body)).complete_structured(REQ)
    assert resp.provider_model is None and resp.parsed == {"a": "x"}


def test_reasoning_effort_passthrough_and_auth_header() -> None:
    seen: list[httpx.Request] = []

    def h(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(200, json=ok_body())

    cfg = ModelConfig(provider="ollama", model_id="m", extra={"reasoning_effort": "none"})
    make(h, cfg=cfg, hosted=True, key=SecretStr("sekret")).complete_structured(REQ)
    assert json.loads(seen[0].content)["reasoning_effort"] == "none"
    assert seen[0].headers["authorization"] == "Bearer sekret"


def test_schema_rejected_falls_back_to_json_object() -> None:
    bodies: list[dict] = []

    def h(r: httpx.Request) -> httpx.Response:
        b = json.loads(r.content)
        bodies.append(b)
        if b["response_format"]["type"] == "json_schema":
            return httpx.Response(400, json={"error": "response_format json_schema unsupported"})
        return httpx.Response(200, json=ok_body())

    resp = make(h).complete_structured(REQ)
    assert [b["response_format"]["type"] for b in bodies] == ["json_schema", "json_object"]
    assert resp.response_mode == "json_object" and resp.schema_fallback_used
    assert "JSON Schema" in bodies[1]["messages"][0]["content"]


def test_invalid_json_sets_parse_error_no_repair() -> None:
    resp = make(lambda r: httpx.Response(200, json=ok_body('{"a": "x",}'))).complete_structured(REQ)
    assert resp.parsed is None and resp.parse_error and resp.raw_text == '{"a": "x",}'


def test_non_object_json() -> None:
    resp = make(lambda r: httpx.Response(200, json=ok_body("[1]"))).complete_structured(REQ)
    assert resp.parsed is None and resp.parse_error


@pytest.mark.parametrize("status", [429, 500, 503])
def test_infra_statuses(status: int) -> None:
    with pytest.raises(LlmCallError) as ei:
        make(lambda r: httpx.Response(status, text="no")).complete_structured(REQ)
    assert ei.value.kind is FailureKind.INFRA


def test_timeout_and_connection_error() -> None:
    def to(r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    def ce(r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(LlmCallError, match="timeout"):
        make(to).complete_structured(REQ)
    with pytest.raises(LlmCallError, match="connection"):
        make(ce).complete_structured(REQ)


def test_unrelated_400_is_clear_model_error() -> None:
    with pytest.raises(LlmCallError, match="rejected") as ei:
        make(lambda r: httpx.Response(400, text="bad temperature")).complete_structured(REQ)
    assert ei.value.kind is FailureKind.MODEL


def test_hosted_usage_and_cost() -> None:
    resp = make(lambda r: httpx.Response(200, json=ok_body()), hosted=True).complete_structured(REQ)
    assert resp.input_tokens == 1000 and resp.output_tokens == 500
    assert resp.cost_usd == Decimal("0.007")  # 1000*2/1e6 + 500*10/1e6


def test_unknown_price_refuses_hosted_without_network() -> None:
    called: list[int] = []

    def h(r: httpx.Request) -> httpx.Response:
        called.append(1)
        return httpx.Response(200, json=ok_body())

    llm = OpenAICompatibleLlm(
        ModelConfig(provider="openai_compatible", model_id="unpriced"),
        base_url="http://x/v1",
        is_hosted=True,
        transport=httpx.MockTransport(h),
    )
    with pytest.raises(BudgetExceededError):
        llm.complete_structured(REQ)
    assert not called


def test_repr_hides_key() -> None:
    llm = make(lambda r: httpx.Response(200), key=SecretStr("sekret"))
    assert "sekret" not in repr(llm)
