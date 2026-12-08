"""OpenAI-compatible chat-completions client (Ollama, OpenRouter, Gemini, OpenAI).

Ollama notes (verified 2026-11 against docs.ollama.com):
- /v1/chat/completions supports response_format, seed, temperature, top_p, max_tokens and
  `reasoning_effort`. Thinking is disabled for boolean-thinking models (Qwen3) with
  `reasoning_effort: "none"` (docs: '"none" requests false'). `think` is NOT a chat-completions
  field there (native /api/chat only), so we expose it through config.extra["reasoning_effort"].
- Ollama's docs only mention `response_format` generically; json_schema acceptance is detected at
  runtime and we fall back to json_object, recording the mode in `OpenAICompatResponse`.
No retries here: the caller decides.
"""

from __future__ import annotations

import json
import time
from decimal import Decimal
from typing import Any

import httpx
from pydantic import SecretStr

from qurylys.core.config import ModelPrice
from qurylys.inference.base import (
    BudgetExceededError,
    FailureKind,
    LlmCallError,
    LlmResponse,
    ModelConfig,
    OutputModeFallbackRefusedError,
    StructuredRequest,
)
from qurylys.inference.budget import TRUNCATION_RATIO, get_context_tokens
from qurylys.inference.endpoint import base_url_is_local, validate_extra_body


class OpenAICompatResponse(LlmResponse):
    response_mode: str  # "json_schema" | "json_object"
    schema_fallback_used: bool = False
    requested_response_mode: str | None = None  # what the config asked for (confound check)

    def output_mode_metadata(self) -> dict[str, Any]:
        """Effective output mode, for the raw-response metadata a runner persists (JSON-safe)."""
        return {
            "requested_response_mode": self.requested_response_mode,
            "response_mode": self.response_mode,
            "schema_fallback_used": self.schema_fallback_used,
        }


def compute_cost_usd(price: ModelPrice, input_tokens: int, output_tokens: int) -> Decimal:
    return (
        Decimal(input_tokens) * price.input_per_1m + Decimal(output_tokens) * price.output_per_1m
    ) / Decimal(1_000_000)


_SCHEMA_REJECT_HINTS = ("response_format", "json_schema", "schema", "structured")


class OpenAICompatibleLlm:
    def __init__(
        self,
        config: ModelConfig,
        *,
        base_url: str,
        is_hosted: bool,
        api_key: SecretStr | None = None,
        prices: dict[str, ModelPrice] | None = None,
        transport: httpx.BaseTransport | None = None,
        trust_env: bool = True,
        allow_schema_fallback: bool = True,
        allow_output_mode_fallback: bool = True,
    ) -> None:
        self._config = config
        self._base_url = base_url.rstrip("/")
        # Derived from the URL, never trusted from the caller: remote => hosted, loopback => not.
        self._is_hosted = not base_url_is_local(self._base_url)
        # The key goes only to hosted https endpoints (the factory also enforces the allowlist).
        self._api_key = (
            api_key if self._is_hosted and self._base_url.startswith("https://") else None
        )
        self._extra_body = validate_extra_body(
            config.extra.get("extra_body"), hosted=self._is_hosted
        )
        self._price = (prices or {}).get(config.model_id)
        self._allow_schema_fallback = allow_schema_fallback
        # Strict mode for experiments: a json_schema -> json_object switch changes the
        # treatment, so instead of silently falling back the call raises
        # OutputModeFallbackRefusedError (not a model result: the research runner aborts).
        self._allow_output_mode_fallback = allow_output_mode_fallback
        self._client = httpx.Client(
            transport=transport, timeout=config.timeout_s, trust_env=trust_env
        )

    @property
    def config(self) -> ModelConfig:
        return self._config

    @property
    def is_hosted(self) -> bool:
        return self._is_hosted

    def __repr__(self) -> str:  # never leak the key
        return f"OpenAICompatibleLlm({self._config.model_id!r}, hosted={self._is_hosted})"

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self._api_key is not None:
            h["Authorization"] = f"Bearer {self._api_key.get_secret_value()}"
        return h

    def _body(self, request: StructuredRequest, mode: str) -> dict[str, Any]:
        c = self._config
        system = request.system
        if mode == "json_object":
            system += (
                "\n\nRespond with a single JSON object matching this JSON Schema:\n"
                + json.dumps(request.json_schema, ensure_ascii=False)
            )
            rf: dict[str, Any] = {"type": "json_object"}
        else:
            rf = {
                "type": "json_schema",
                "json_schema": {
                    "name": request.schema_name,
                    "schema": request.json_schema,
                    "strict": True,
                },
            }
        body: dict[str, Any] = {
            "model": c.model_id,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": request.user},
            ],
            "temperature": c.temperature,
            "top_p": c.top_p,
            "max_tokens": c.max_output_tokens,
            "response_format": rf,
        }
        if c.seed is not None:
            body["seed"] = c.seed
        if "reasoning_effort" in c.extra:
            body["reasoning_effort"] = c.extra["reasoning_effort"]
        body.update(self._extra_body)
        return body

    def _post(self, body: dict[str, Any]) -> httpx.Response:
        try:
            return self._send(body)
        except (httpx.ConnectTimeout, httpx.PoolTimeout) as e:  # never reached the provider
            raise LlmCallError(f"timeout: {type(e).__name__}") from e
        except httpx.TimeoutException as e:  # request was sent: generation may be billed
            raise LlmCallError(f"timeout: {type(e).__name__}", possibly_billed=True) from e
        except (httpx.ConnectError, httpx.UnsupportedProtocol) as e:
            raise LlmCallError(f"connection error: {type(e).__name__}") from e
        except httpx.TransportError as e:  # broke after (possibly) sending
            raise LlmCallError(f"connection error: {type(e).__name__}", possibly_billed=True) from e

    def _send(self, body: dict[str, Any]) -> httpx.Response:
        """Transport hook; bounded protocols may stream without changing error accounting."""
        return self._client.post(
            f"{self._base_url}/chat/completions", json=body, headers=self._headers()
        )

    def complete_structured(self, request: StructuredRequest) -> OpenAICompatResponse:
        if self._is_hosted and self._price is None:
            raise BudgetExceededError(
                f"no price configured for hosted model {self._config.model_id!r}; "
                "set QURYLYS_LLM_PRICES to avoid untracked spend"
            )
        start = time.monotonic()
        mode = str(self._config.extra.get("response_mode", "json_schema"))
        requested_mode = mode
        fallback = False
        resp = self._post(self._body(request, mode))
        if self._allow_schema_fallback and mode == "json_schema" and resp.status_code in (400, 422):
            low = resp.text.lower()
            if any(h in low for h in _SCHEMA_REJECT_HINTS):
                if not self._allow_output_mode_fallback:
                    raise OutputModeFallbackRefusedError(
                        f"{OutputModeFallbackRefusedError.REASON}: provider rejected json_schema "
                        f"({resp.status_code}) and strict mode forbids falling back to json_object"
                    )
                mode, fallback = "json_object", True
                resp = self._post(self._body(request, mode))
        latency_ms = int((time.monotonic() - start) * 1000)
        self._raise_for_status(resp, hosted=self._is_hosted)

        try:
            data = resp.json()
            choice = data["choices"][0]
            raw = choice["message"].get("content") or ""
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
            raise LlmCallError(
                f"malformed provider response: {type(e).__name__}", possibly_billed=True
            ) from e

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

        usage = data.get("usage") or {}
        in_tok = usage.get("prompt_tokens")
        out_tok = usage.get("completion_tokens")
        self._check_not_truncated(in_tok)
        cost: Decimal | None = None
        if not self._is_hosted:
            cost = Decimal(0)
        elif self._price is not None and in_tok is not None and out_tok is not None:
            cost = compute_cost_usd(self._price, int(in_tok), int(out_tok))
        return OpenAICompatResponse(
            raw_text=raw,
            parsed=parsed,
            parse_error=err,
            finish_reason=choice.get("finish_reason"),
            input_tokens=in_tok,
            output_tokens=out_tok,
            latency_ms=latency_ms,
            cost_usd=cost,
            provider_request_id=data.get("id"),
            # Metadata only: a non-string value is not logged and must not turn a billed,
            # successful answer into a failure.
            provider_model=model if isinstance(model := data.get("model"), str) else None,
            response_mode=mode,
            schema_fallback_used=fallback,
            requested_response_mode=requested_mode,
        )

    def _context_tokens(self) -> int | None:
        """Serving window: config.extra['context_tokens'], else the local default (hosted
        windows are only checked when configured)."""
        configured = self._config.extra.get("context_tokens")
        if isinstance(configured, int) and configured > 0:
            return configured
        return None if self._is_hosted else get_context_tokens()

    def _check_not_truncated(self, prompt_tokens: object) -> None:
        """A prompt that fills >= 95% of the window was (or may have been) cut by the server:
        the answer is based on partial input, so it is an error, not a result (B3 #19)."""
        window = self._context_tokens()
        if window is None or not isinstance(prompt_tokens, int):
            return
        if prompt_tokens >= window * TRUNCATION_RATIO:
            raise LlmCallError(
                f"context_truncated: prompt_tokens {prompt_tokens} >= "
                f"{int(TRUNCATION_RATIO * 100)}% of the {window}-token context; "
                "the input was truncated",
                kind=FailureKind.MODEL,
                possibly_billed=self._is_hosted,
            )

    @staticmethod
    def _raise_for_status(resp: httpx.Response, *, hosted: bool = True) -> None:
        code = resp.status_code
        if code < 400:
            return
        # Hosted bodies can echo the prompt or secrets: never copy them into errors/ledgers.
        snippet = "" if hosted else f": {resp.text[:300]}"
        if code == 429:
            raise LlmCallError(f"rate limited (429){snippet}")
        if code >= 500:
            raise LlmCallError(f"provider error ({code}){snippet}", possibly_billed=True)
        if code in (400, 422):
            if "context size" in resp.text.lower() or "context length" in resp.text.lower():
                raise LlmCallError(
                    f"context_overflow: the prompt does not fit the model context window{snippet}",
                    kind=FailureKind.MODEL,
                )
            raise LlmCallError(
                f"request rejected ({code}), check schema/params{snippet}",
                kind=FailureKind.MODEL,
            )
        raise LlmCallError(f"HTTP {code}{snippet}")
