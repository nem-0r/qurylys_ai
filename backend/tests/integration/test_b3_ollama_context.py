"""B3 #19/#23 against the REAL local Ollama: the budgeted prompt fits, the estimate bounds usage.

Skipped when Ollama or the model is not available."""

import random

import httpx
import pytest

from qurylys.extraction.llm.prompt import build_request
from qurylys.extraction.rules.text import PageText
from qurylys.inference.base import ModelConfig
from qurylys.inference.budget import estimate_tokens_fit, get_context_tokens
from qurylys.inference.openai_compat import OpenAICompatibleLlm

pytestmark = pytest.mark.integration

URL = "http://localhost:11434"
MODEL = "qwen3:4b-instruct-2507-q4_K_M"


@pytest.fixture(scope="module")
def llm() -> OpenAICompatibleLlm:
    try:
        tags = httpx.get(f"{URL}/api/tags", timeout=3).json()
    except Exception as exc:
        pytest.skip(f"Ollama not available: {exc}")
    if MODEL not in {m["name"] for m in tags.get("models", [])}:
        pytest.skip(f"{MODEL} not pulled")
    cfg = ModelConfig(
        provider="ollama", model_id=MODEL, max_output_tokens=32, timeout_s=600, seed=0,
        extra={"reasoning_effort": "none"},
    )  # fmt: skip
    return OpenAICompatibleLlm(cfg, base_url=f"{URL}/v1", is_hosted=False)


def _long_number_heavy_pages(chars: int) -> list[PageText]:
    rnd = random.Random(3)
    words = ["Подрядчик", "обязуется", "выполнить", "работы", "Тапсырыс", "беруші", "смета", "№"]
    out: list[str] = []
    n = 0
    while n < chars:
        w = f"{rnd.choice(words)} {rnd.randint(1, 99999)}"
        out.append(w)
        n += len(w) + 1
    return [PageText(page_no=1, width=595.0, height=842.0, text=" ".join(out))]


def test_30000_char_number_heavy_document_fits_the_real_context_window(
    llm: OpenAICompatibleLlm,
) -> None:
    req, truncated = build_request(["contract_number"], _long_number_heavy_pages(30000), 30000)
    assert truncated is True
    resp = llm.complete_structured(req)  # would raise context_overflow / context_truncated
    ctx = get_context_tokens()
    assert resp.input_tokens is not None and resp.input_tokens < 0.95 * ctx
    # the conservative estimate is not below what the real tokenizer charged
    assert estimate_tokens_fit(req.system + req.user) >= resp.input_tokens - 64
