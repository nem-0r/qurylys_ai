"""Served-model identity check (Codex round-2 #14).

Freeze records an Ollama ``model_digest`` but a tag is mutable: re-pulling ``qwen:8b`` swaps the
weights under the same name. Before each call the production factory asks the server which
digest the tag resolves to (``GET /api/tags``) and refuses on mismatch.

Hosted providers: the frozen identity is the dated snapshot id sent as ``model`` (freeze refuses
mutable aliases); the response adapter does not echo the served model, so there is nothing to
compare after the call (documented limitation).
"""

from collections.abc import Callable

import httpx

from qurylys.inference.base import LlmCallError

DigestFetcher = Callable[[str], str | None]
"""model_id (tag) -> digest currently served for it, or None if the server does not have it."""


def normalize_digest(digest: str | None) -> str:
    d = (digest or "").strip().lower()
    return d.removeprefix("sha256:")


def ollama_digest_fetcher(
    base_url: str, *, timeout_s: float = 10.0, transport: httpx.BaseTransport | None = None
) -> DigestFetcher:
    url = base_url.rstrip("/") + "/api/tags"

    def fetch(model_id: str) -> str | None:
        try:
            with httpx.Client(transport=transport, timeout=timeout_s) as c:
                resp = c.get(url)
            resp.raise_for_status()
            models = resp.json().get("models") or []
        except (httpx.HTTPError, ValueError, AttributeError) as e:
            # nothing was sent to the model: a retryable infra failure, never a silent pass
            raise LlmCallError(f"cannot verify served model digest: {type(e).__name__}") from e
        wanted = {model_id, model_id if ":" in model_id else f"{model_id}:latest"}
        for m in models:
            if isinstance(m, dict) and (m.get("name") in wanted or m.get("model") in wanted):
                d = m.get("digest")
                return str(d) if d else None
        return None

    return fetch
