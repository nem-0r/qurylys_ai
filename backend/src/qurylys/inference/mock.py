"""Deterministic scripted LLM for tests and offline runs. Zero cost, no network."""

from __future__ import annotations

import hashlib
import json
import threading
from collections import deque
from decimal import Decimal
from typing import Any

from qurylys.inference.base import (
    FailureKind,
    LlmCallError,
    LlmResponse,
    ModelConfig,
    StructuredRequest,
)

Scripted = dict[str, Any] | str | LlmResponse | Exception


def request_hash(request: StructuredRequest) -> str:
    payload = json.dumps(request.model_dump(), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def timeout_error() -> LlmCallError:
    return LlmCallError("mock: request timed out", kind=FailureKind.INFRA, possibly_billed=True)


def rate_limit_error() -> LlmCallError:
    return LlmCallError("mock: rate limited (429)", kind=FailureKind.INFRA)


class MockLlm:
    """Resolution order per call: fixture by request hash, then FIFO queue, then default.

    Scripted values: dict -> JSON-encoded answer; str -> raw text (invalid JSON allowed);
    LlmResponse -> returned as is; Exception -> raised.
    """

    def __init__(
        self,
        config: ModelConfig | None = None,
        *,
        queue: list[Scripted] | None = None,
        fixtures: dict[str, Scripted] | None = None,
        default: Scripted | None = None,
        is_hosted: bool = False,
        cost_usd: Decimal | None = Decimal(0),
    ) -> None:
        self._config = config or ModelConfig(provider="mock", model_id="mock-model")
        self._queue: deque[Scripted] = deque(queue or [])
        self._fixtures = dict(fixtures or {})
        self._default = default
        self._is_hosted = is_hosted
        self._cost = cost_usd
        self._lock = threading.Lock()
        self.calls: list[StructuredRequest] = []

    @property
    def config(self) -> ModelConfig:
        return self._config

    @property
    def is_hosted(self) -> bool:
        return self._is_hosted

    def enqueue(self, item: Scripted) -> None:
        with self._lock:
            self._queue.append(item)

    def complete_structured(self, request: StructuredRequest) -> LlmResponse:
        with self._lock:
            self.calls.append(request)
            h = request_hash(request)
            if h in self._fixtures:
                item = self._fixtures[h]
            elif self._queue:
                item = self._queue.popleft()
            elif self._default is not None:
                item = self._default
            else:
                raise LlmCallError("mock: no scripted response left", kind=FailureKind.INFRA)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, LlmResponse):
            return item
        raw = item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
        parsed: dict[str, Any] | None = None
        err: str | None = None
        try:
            val = json.loads(raw)
            if isinstance(val, dict):
                parsed = val
            else:
                err = "JSON root is not an object"
        except json.JSONDecodeError as e:
            err = f"invalid JSON: {e}"
        return LlmResponse(
            raw_text=raw,
            parsed=parsed,
            parse_error=err,
            finish_reason="stop",
            input_tokens=(len(request.system) + len(request.user)) // 4,
            output_tokens=len(raw) // 4,
            latency_ms=0,
            cost_usd=self._cost,
            provider_request_id=f"mock-{h[:12]}",
        )
