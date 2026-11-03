"""Endpoint policy for OpenAI-compatible providers (SSRF / key-exfiltration / cost-bypass guard).

- A loopback host (localhost, 127.0.0.0/8, ::1) is *local*: never hosted, never receives a key.
- Any other host is *hosted*: https is required, userinfo is forbidden and the host must be in
  `Settings.hosted_llm_allowed_hosts` (exact match). The classification comes from the URL, never
  from client-supplied config, so `extra.is_hosted=false` cannot switch the budget guard off.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from urllib.parse import urlsplit

from qurylys.core.config import Settings
from qurylys.inference.base import LlmCallError, ModelConfig


def is_local_host(host: str | None) -> bool:
    if not host:
        return False
    h = host.strip("[]").lower()
    if h == "localhost" or h.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def base_url_is_local(base_url: str) -> bool:
    try:
        return is_local_host(urlsplit(base_url).hostname)
    except ValueError:
        return False


@dataclass(frozen=True)
class Endpoint:
    base_url: str
    is_hosted: bool
    send_key: bool


def resolve_endpoint(base_url: str, settings: Settings) -> Endpoint:
    """Validate `base_url` against policy. Raises LlmCallError (nothing is ever sent)."""
    try:
        parts = urlsplit(base_url.strip())
        host = parts.hostname
        _ = parts.port  # validates the port
    except ValueError as e:
        raise LlmCallError("invalid endpoint URL") from e
    if parts.scheme not in ("http", "https") or not host:
        raise LlmCallError("endpoint URL must be http(s) with a host")
    if parts.username or parts.password:
        raise LlmCallError("credentials inside the endpoint URL are not allowed")
    clean = base_url.strip().rstrip("/")
    if is_local_host(host):
        return Endpoint(clean, is_hosted=False, send_key=False)
    if parts.scheme != "https":
        raise LlmCallError("hosted endpoints must use https")
    allowed = {h.lower() for h in settings.hosted_llm_allowed_hosts}
    if host.lower() not in allowed:
        raise LlmCallError(
            f"host {host!r} is not in QURYLYS_HOSTED_LLM_ALLOWED_HOSTS; the API key is not sent"
        )
    return Endpoint(clean, is_hosted=True, send_key=True)


def openai_compatible_endpoint(config: ModelConfig, settings: Settings) -> Endpoint:
    base = config.extra.get("base_url") or settings.hosted_llm_base_url
    if not base:
        raise LlmCallError("openai_compatible needs extra.base_url or hosted_llm_base_url")
    return resolve_endpoint(str(base), settings)


# --- extra_body -------------------------------------------------------------------------

# Parameters that change what is sent/billed after the budget estimate was made.
RESERVED_BODY_KEYS = frozenset(
    {
        "model",
        "messages",
        "max_tokens",
        "max_completion_tokens",
        "n",
        "best_of",
        "stream",
        "stream_options",
        "response_format",
        "temperature",
        "top_p",
        "seed",
        "tools",
        "tool_choice",
        "functions",
        "function_call",
        "prompt",
        "input",
        "user",
        "logprobs",
        "top_logprobs",
    }
)
# Harmless sampling/decoding knobs a hosted provider may receive.
HOSTED_EXTRA_BODY_ALLOWED = frozenset(
    {
        "top_k",
        "min_p",
        "repetition_penalty",
        "frequency_penalty",
        "presence_penalty",
        "stop",
        "reasoning_effort",
    }
)


def validate_extra_body(extra_body: object, *, hosted: bool) -> dict[str, object]:
    if extra_body is None:
        return {}
    if not isinstance(extra_body, dict):
        raise LlmCallError("extra.extra_body must be an object")
    bad = [
        k
        for k in extra_body
        if k in RESERVED_BODY_KEYS or (hosted and k not in HOSTED_EXTRA_BODY_ALLOWED)
    ]
    if bad:
        raise LlmCallError(f"extra_body keys not allowed: {sorted(map(str, bad))}")
    return dict(extra_body)
