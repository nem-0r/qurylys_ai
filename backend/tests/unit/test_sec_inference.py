"""Findings #2-#6: hosted endpoint allowlist, is_hosted derivation, extra_body, shared budget."""

import json
import threading
from decimal import Decimal

import httpx
import pytest

from qurylys.core.config import ModelPrice, Settings
from qurylys.inference.base import (
    BudgetExceededError,
    LlmCallError,
    ModelConfig,
    StructuredRequest,
)
from qurylys.inference.budget import BudgetGuard, InMemoryLedger
from qurylys.inference.factory import build_guarded_provider, build_provider
from qurylys.inference.mock import MockLlm
from qurylys.inference.openai_compat import OpenAICompatibleLlm

REQ = StructuredRequest(system="s" * 30, user="u" * 30, json_schema={"type": "object"})
PRICES = {"m": ModelPrice(input_per_1m=Decimal(1), output_per_1m=Decimal(1))}
OK = {
    "id": "r",
    "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
}


def cfg(**extra: object) -> ModelConfig:
    return ModelConfig(provider="openai_compatible", model_id="m", max_output_tokens=1, extra=extra)


def settings(**kw: object) -> Settings:
    base: dict[str, object] = {
        "hosted_llm_enabled": True,
        "hosted_llm_api_key": "sk-secret",
        "hosted_llm_base_url": "https://api.openai.com/v1",
        "llm_prices": PRICES,
    }
    return Settings(**{**base, **kw})  # type: ignore[arg-type]


# ---- #2 allowlist -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/v1",  # not allowlisted
        "http://api.openai.com/v1",  # https required
        "https://api.openai.com.evil.example/v1",  # suffix trick
        "https://user:pw@api.openai.com/v1",  # userinfo
        "https://169.254.169.254/latest",  # metadata service
        "http://10.0.0.5:8000/v1",  # internal network is "remote" => needs https + allowlist
        "ftp://api.openai.com/v1",
    ],
)
def test_non_allowlisted_or_insecure_hosted_url_rejected(url: str) -> None:
    with pytest.raises(LlmCallError):
        build_provider(cfg(base_url=url), settings())


def test_key_only_sent_to_allowlisted_host() -> None:
    seen: list[httpx.Request] = []

    def h(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(200, json=OK)

    p = build_provider(
        cfg(base_url="https://openrouter.ai/api/v1"), settings(), transport=httpx.MockTransport(h)
    )
    assert p.is_hosted is True
    p.complete_structured(REQ)
    assert seen[0].headers["authorization"] == "Bearer sk-secret"
    assert seen[0].url.host == "openrouter.ai"


def test_local_endpoint_never_receives_the_hosted_key() -> None:
    seen: list[httpx.Request] = []

    def h(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(200, json=OK)

    p = build_provider(
        cfg(base_url="http://localhost:8000/v1"), settings(), transport=httpx.MockTransport(h)
    )
    assert p.is_hosted is False
    p.complete_structured(REQ)
    assert "authorization" not in seen[0].headers


def test_agent_chat_model_applies_same_allowlist() -> None:
    from qurylys.agents.model import build_chat_model

    with pytest.raises(LlmCallError):
        build_chat_model(cfg(base_url="https://evil.example/v1"), settings())


# ---- #3 is_hosted cannot be forced false for remote ----------------------------------------


def test_is_hosted_flag_cannot_disable_hosted_for_remote_host() -> None:
    p = build_provider(cfg(is_hosted=False), settings())
    assert p.is_hosted is True
    led = InMemoryLedger()
    g = build_guarded_provider(
        cfg(is_hosted=False), settings(hosted_llm_enabled=False), led, transport=None
    )
    with pytest.raises(BudgetExceededError, match="disabled"):
        g.complete_structured(REQ)


def test_constructor_derives_hosted_from_host() -> None:
    remote = OpenAICompatibleLlm(cfg(), base_url="https://api.openai.com/v1", is_hosted=False)
    assert remote.is_hosted is True
    local = OpenAICompatibleLlm(cfg(), base_url="http://127.0.0.1:11434/v1", is_hosted=True)
    assert local.is_hosted is False


# ---- #4 extra_body ----------------------------------------------------------------------


@pytest.mark.parametrize("key", ["max_tokens", "model", "messages", "max_completion_tokens", "n"])
def test_extra_body_cannot_override_reserved_keys(key: str) -> None:
    with pytest.raises(LlmCallError):
        build_provider(cfg(extra_body={key: 10000}), settings())


def test_hosted_extra_body_is_allowlisted_only() -> None:
    with pytest.raises(LlmCallError):
        build_provider(cfg(extra_body={"unknown_knob": 1}), settings())
    sent: list[dict] = []

    def h(r: httpx.Request) -> httpx.Response:
        sent.append(json.loads(r.content))
        return httpx.Response(200, json=OK)

    p = build_provider(cfg(extra_body={"top_k": 5}), settings(), transport=httpx.MockTransport(h))
    p.complete_structured(REQ)
    assert sent[0]["top_k"] == 5 and sent[0]["max_tokens"] == 1 and sent[0]["model"] == "m"


# ---- #5 shared reservations -------------------------------------------------------------


def test_two_guards_share_reservations() -> None:
    gate = threading.Event()
    entered = threading.Event()

    class Slow(MockLlm):
        def complete_structured(self, request):  # type: ignore[no-untyped-def]
            entered.set()
            gate.wait(5)
            return super().complete_structured(request)

    c = ModelConfig(provider="mock", model_id="m", max_output_tokens=1000)
    led = InMemoryLedger()
    # one call estimates ~0.001014; cap fits one reservation only
    g1 = BudgetGuard(
        Slow(c, is_hosted=True, default={"a": 1}),
        led,
        hosted_enabled=True,
        budget_usd="0.0015",
        prices=PRICES,
    )
    g2 = BudgetGuard(
        MockLlm(c, is_hosted=True, default={"a": 1}),
        led,
        hosted_enabled=True,
        budget_usd="0.0015",
        prices=PRICES,
    )
    t = threading.Thread(target=lambda: g1.complete_structured(REQ))
    t.start()
    assert entered.wait(5)
    with pytest.raises(BudgetExceededError):
        g2.complete_structured(REQ)  # g1's in-flight reservation counts
    gate.set()
    t.join(5)


# ---- #6 possibly-billed failures are charged -----------------------------------------------


def _hosted_guard(handler, led: InMemoryLedger) -> BudgetGuard:  # type: ignore[no-untyped-def]
    return build_guarded_provider(
        cfg(), settings(hosted_llm_budget_usd=1.0), led, transport=httpx.MockTransport(handler)
    )


def test_read_timeout_after_send_is_charged_pessimistically() -> None:
    def h(r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=r)

    led = InMemoryLedger()
    with pytest.raises(LlmCallError):
        _hosted_guard(h, led).complete_structured(REQ)
    assert led.hosted_spend_usd() > 0
    assert led.entries[-1].outcome == "infra_failure"


def test_5xx_and_malformed_after_send_are_charged() -> None:
    led = InMemoryLedger()
    with pytest.raises(LlmCallError):
        _hosted_guard(lambda r: httpx.Response(502, text="bad gateway"), led).complete_structured(
            REQ
        )
    first = led.hosted_spend_usd()
    assert first > 0
    with pytest.raises(LlmCallError):
        _hosted_guard(lambda r: httpx.Response(200, json={"nope": 1}), led).complete_structured(REQ)
    assert led.hosted_spend_usd() > first


def test_connect_error_and_4xx_rejections_are_free() -> None:
    def refuse(r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=r)

    led = InMemoryLedger()
    with pytest.raises(LlmCallError):
        _hosted_guard(refuse, led).complete_structured(REQ)
    with pytest.raises(LlmCallError):
        _hosted_guard(lambda r: httpx.Response(401, text="nope"), led).complete_structured(REQ)
    with pytest.raises(LlmCallError):
        _hosted_guard(lambda r: httpx.Response(429, text="slow down"), led).complete_structured(REQ)
    assert led.hosted_spend_usd() == 0


def test_provider_error_body_not_echoed_for_hosted() -> None:
    led = InMemoryLedger()
    with pytest.raises(LlmCallError) as ei:
        _hosted_guard(
            lambda r: httpx.Response(500, text="echo of prompt: SECRET-DOC-TEXT"), led
        ).complete_structured(REQ)
    assert "SECRET-DOC-TEXT" not in str(ei.value)
    assert "SECRET-DOC-TEXT" not in (led.entries[-1].error or "")
