import json
import uuid
from contextlib import contextmanager
from typing import Any

import httpx
import pytest

from qurylys.inference.base import (
    FailureKind,
    LlmCallError,
    ModelConfig,
    OutputModeFallbackRefusedError,
    StructuredRequest,
)
from qurylys.inference.openai_compat import OpenAICompatibleLlm
from qurylys.research import runner

REQ = StructuredRequest(system="s", user="u", json_schema={"type": "object"})
OK = {
    "id": "x",
    "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 5, "completion_tokens": 1},
}


def _llm(**kw):
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        mode = json.loads(request.content)["response_format"]["type"]
        seen.append(mode)
        if mode == "json_schema":
            return httpx.Response(400, text="response_format json_schema unsupported")
        return httpx.Response(200, json=OK)

    llm = OpenAICompatibleLlm(
        ModelConfig(provider="ollama", model_id="m"),
        base_url="http://localhost:11434/v1",
        is_hosted=False,
        transport=httpx.MockTransport(handler),
        **kw,
    )
    return llm, seen


def test_default_falls_back_and_records_effective_mode():
    llm, seen = _llm()
    r = llm.complete_structured(REQ)
    assert seen == ["json_schema", "json_object"]
    assert r.output_mode_metadata() == {
        "requested_response_mode": "json_schema",
        "response_mode": "json_object",
        "schema_fallback_used": True,
    }


def test_strict_refuses_fallback_with_a_dedicated_non_model_error():
    llm, seen = _llm(allow_output_mode_fallback=False)
    with pytest.raises(OutputModeFallbackRefusedError) as ei:
        llm.complete_structured(REQ)
    assert seen == ["json_schema"]
    assert isinstance(ei.value, LlmCallError)  # generic callers still see an LlmCallError
    # never a MODEL failure: it must not be scored as invalid_json / schema_error
    assert ei.value.kind is FailureKind.INFRA
    assert str(ei.value).startswith("output_mode_fallback_refused:")


class _RefusingProvider:
    def __init__(self, cfg: ModelConfig) -> None:
        self.config = cfg
        self.is_hosted = False
        self.calls = 0

    def complete_structured(self, request: StructuredRequest) -> Any:
        self.calls += 1
        raise OutputModeFallbackRefusedError("output_mode_fallback_refused: provider rejected")


def _patch_runner(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Run execute_call without a DB: claim / attempt / settle helpers are recorded."""
    rec: dict[str, Any] = {"released": [], "committed": [], "bumps": 0}
    claim = runner._Claim(
        call_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        token=uuid.uuid4(),
        attempts=0,
        request=REQ,
        doc_type="contract",
        seed=7,
    )

    @contextmanager
    def lock(_sf: Any, _token: Any) -> Any:
        yield True

    def bump(_sf: Any, _claim: Any) -> int:
        rec["bumps"] += 1
        return int(rec["bumps"])

    monkeypatch.setattr(runner, "live_call_lock", lock)
    monkeypatch.setattr(runner, "_claim", lambda *a, **k: claim)
    monkeypatch.setattr(runner, "_bump_attempt", bump)
    monkeypatch.setattr(
        runner, "invocation_config", lambda cfg, seed: ModelConfig(provider="ollama", model_id="m")
    )
    monkeypatch.setattr(runner, "retry_policy", lambda cfg: (3, 0.0))
    monkeypatch.setattr(
        runner,
        "_release",
        lambda sf, c, entry, held=None, **kw: rec["released"].append((entry, kw)),
    )
    monkeypatch.setattr(
        runner, "_commit_attempt", lambda *a, **k: rec["committed"].append(a) or True
    )
    return rec


def test_runner_aborts_instead_of_scoring_or_retrying(monkeypatch: pytest.MonkeyPatch) -> None:
    rec = _patch_runner(monkeypatch)
    providers: list[_RefusingProvider] = []

    def factory(cfg: ModelConfig) -> _RefusingProvider:
        providers.append(_RefusingProvider(cfg))
        return providers[-1]

    config: Any = type("Cfg", (), {"output_schema": {}})()
    with pytest.raises(runner.OutputModeRefusedError) as ei:
        runner.execute_call(
            None,  # type: ignore[arg-type]
            uuid.uuid4(),
            config,
            provider_factory=factory,
            ledger=None,  # type: ignore[arg-type]
            settings=runner.RunnerSettings(sleep=lambda _s: None),
        )
    # aborts the run through the same path as InvocationMismatchError (execute_run -> _fail)
    assert isinstance(ei.value, runner.InvocationMismatchError)
    assert str(ei.value).startswith("output_mode_fallback_refused")
    assert providers[0].calls == 1 and rec["bumps"] == 1  # one request, no retry
    assert rec["committed"] == []  # no terminal write: never scored as invalid_json
    ((entry, kw),) = rec["released"]
    assert kw == {"keep_attempt": True}  # the sent request stays counted
    assert entry.outcome == "infra_failure" and entry.failure_kind is FailureKind.INFRA
    assert entry.error.startswith("output_mode_fallback_refused")


def test_no_fallback_needed_records_requested_equals_effective():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=OK)

    llm = OpenAICompatibleLlm(
        ModelConfig(provider="ollama", model_id="m"),
        base_url="http://localhost:11434/v1",
        is_hosted=False,
        transport=httpx.MockTransport(handler),
        allow_output_mode_fallback=False,
    )
    m = llm.complete_structured(REQ).output_mode_metadata()
    assert m["response_mode"] == m["requested_response_mode"] == "json_schema"
    assert m["schema_fallback_used"] is False
