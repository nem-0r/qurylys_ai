"""B3 #19/#23: token-based context budgeting, post-call truncation check, upper-bound estimate."""

import json
from decimal import Decimal

import httpx
import pytest

from qurylys.core.config import ModelPrice
from qurylys.extraction.llm.prompt import build_request
from qurylys.extraction.rules.text import PageText
from qurylys.inference.base import LlmCallError, ModelConfig, StructuredRequest
from qurylys.inference.budget import (
    BudgetGuard,
    InMemoryLedger,
    estimate_tokens_fit,
    estimate_tokens_upper,
    get_context_tokens,
)
from qurylys.inference.mock import MockLlm
from qurylys.inference.openai_compat import OpenAICompatibleLlm

CTX = get_context_tokens()


def pages(chars: int) -> list[PageText]:
    body = "Подрядчик обязуется выполнить работы по смете №7. " * (chars // 48)
    return [PageText(page_no=1, width=595.0, height=842.0, text=body)]


def _tokens_fit(req: StructuredRequest) -> int:
    return estimate_tokens_fit(req.system + req.user)


# --- #19 budgeting --------------------------------------------------------------------------


def test_default_30000_chars_would_overflow_the_context_but_is_now_cut_to_fit() -> None:
    req, truncated = build_request(["contract_number"], pages(30000), 30000)
    assert truncated is True
    assert _tokens_fit(req) + 512 <= CTX  # prompt + output reserve fits the window


def test_short_document_is_not_truncated() -> None:
    req, truncated = build_request(["contract_number"], pages(600), 30000)
    assert truncated is False and "[page 1]" in req.user


def test_explicit_smaller_char_cap_still_wins() -> None:
    req, truncated = build_request(["contract_number"], pages(5000), 1000)
    assert truncated is True and len(req.user) < 2000


def test_estimate_is_monotonic_and_conservative() -> None:
    ru = "Подрядчик обязуется выполнить работы. " * 50
    nums = "".join(f"{i * 7919 % 100000} " for i in range(400))
    # measured with qwen3 on this machine: RU prose >= 1.6 chars/token, number-heavy ~1.26,
    # digits only 1.0; the fit estimate must not undercount any of them
    assert estimate_tokens_fit(ru) >= len(ru) / 1.6
    assert estimate_tokens_fit(nums) >= len(nums) / 1.26
    assert estimate_tokens_upper("1234567890" * 50) >= 500  # digits-only: 1 token per char
    assert estimate_tokens_upper("🏗️" * 100) >= 400  # astral symbols: several tokens each


# --- #19 post-call verification ---------------------------------------------------------------


def _llm(prompt_tokens: int, *, ctx: int | None = 8192) -> OpenAICompatibleLlm:
    def handler(r: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "x",
                "choices": [{"message": {"content": '{"a": "x"}'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": 5},
            },
        )

    extra = {} if ctx is None else {"context_tokens": ctx}
    return OpenAICompatibleLlm(
        ModelConfig(provider="ollama", model_id="m", extra=extra),
        base_url="http://localhost/v1",
        is_hosted=False,
        transport=httpx.MockTransport(handler),
    )


REQ = StructuredRequest(system="s", user="u", json_schema={"type": "object"})


def test_prompt_tokens_at_95_percent_of_context_is_treated_as_truncated() -> None:
    with pytest.raises(LlmCallError, match="truncat") as ei:
        _llm(7783).complete_structured(REQ)
    assert ei.value.kind.value == "model"  # deterministic for this input: never blindly retried
    with pytest.raises(LlmCallError, match="truncat"):
        _llm(8192).complete_structured(REQ)
    assert _llm(7782).complete_structured(REQ).parsed == {"a": "x"}


def test_ollama_context_overflow_400_is_reported_as_context_overflow() -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "request (9396 tokens) exceeds the available context size "
                    "(8192 tokens), try increasing it"
                }
            },
        )

    llm = OpenAICompatibleLlm(
        ModelConfig(provider="ollama", model_id="m"),
        base_url="http://localhost/v1",
        is_hosted=False,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(LlmCallError, match="context_overflow"):
        llm.complete_structured(REQ)


# --- #23 upper bound ----------------------------------------------------------------------------

PRICES = {"m": ModelPrice(input_per_1m=Decimal(1), output_per_1m=Decimal(1))}


def _guard(max_out: int = 100, extra: dict | None = None) -> BudgetGuard:
    cfg = ModelConfig(provider="mock", model_id="m", max_output_tokens=max_out, extra=extra or {})
    return BudgetGuard(
        MockLlm(cfg, is_hosted=True, default={"a": 1}),
        InMemoryLedger(),
        hosted_enabled=True,
        budget_usd=10,
        prices=PRICES,
    )


@pytest.mark.parametrize(
    ("text", "measured_chars_per_token"),
    [
        ("Подрядчик обязуется выполнить работы. " * 80, 1.6),  # RU/KZ prose (measured 1.62-1.75)
        (" ".join(str(i * 7919 % 100000) for i in range(500)), 1.26),  # number-heavy (measured)
        ("1234567890" * 300, 1.0),  # digits only (measured)
        ("🏗️👷✅" * 200, 1.0),  # emoji (measured 1.0 on qwen3; other tokenizers cost more)
    ],
)
def test_estimate_is_an_upper_bound_of_measured_input_tokens(
    text: str, measured_chars_per_token: float
) -> None:
    req = StructuredRequest(system="sys", user=text, json_schema={"type": "object"})
    g = _guard(max_out=100)
    est = g.estimate_cost_usd(req)
    real_tokens = Decimal(len(text) / measured_chars_per_token)
    actual_cost = (real_tokens + 100) / Decimal(1_000_000)
    assert est >= actual_cost


def test_estimate_is_capped_by_the_model_context_window() -> None:
    req = StructuredRequest(system="s", user="я" * 500_000, json_schema={"type": "object"})
    capped = _guard(max_out=100, extra={"context_tokens": 8000}).estimate_cost_usd(req)
    assert capped == (Decimal(8000) + 100) / Decimal(1_000_000)


def test_json_schema_text_counts_toward_the_estimate() -> None:
    schema = {"type": "object", "properties": {f"f{i}": {"type": "string"} for i in range(200)}}
    big = StructuredRequest(system="s", user="u", json_schema=schema)
    small = StructuredRequest(system="s", user="u", json_schema={"type": "object"})
    g = _guard()
    assert g.estimate_cost_usd(big) > g.estimate_cost_usd(small)
    assert len(json.dumps(schema)) > 1000
