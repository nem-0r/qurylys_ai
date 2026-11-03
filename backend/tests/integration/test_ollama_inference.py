"""Calls a local Ollama model if one is already pulled. Never downloads anything."""

import os

import httpx
import pytest

from qurylys.core.config import Settings
from qurylys.inference.base import ModelConfig, StructuredRequest
from qurylys.inference.factory import build_provider

pytestmark = pytest.mark.ollama


def test_local_ollama_structured_call() -> None:
    s = Settings()
    try:
        tags = httpx.get(f"{s.ollama_base_url}/api/tags", timeout=2).json()["models"]
    except (httpx.HTTPError, KeyError, ValueError):
        pytest.skip("Ollama not running")
    names = [m["name"] for m in tags]
    model = os.environ.get("QURYLYS_OLLAMA_TEST_MODEL") or (names[0] if names else None)
    if not model:
        pytest.skip("no local Ollama models pulled")
    cfg = ModelConfig(
        provider="ollama", model_id=model, seed=1, max_output_tokens=256, timeout_s=300
    )
    llm = build_provider(cfg, s)
    resp = llm.complete_structured(
        StructuredRequest(
            system="Extract the city. Answer in JSON.",
            user="The office is in Astana.",
            json_schema={
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
            },
        )
    )
    assert resp.raw_text and resp.latency_ms > 0
