"""Real local model on a synthetic contract. Skips when Ollama (or a pulled model) is absent."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pymupdf
import pytest

from qurylys.core.config import Settings
from qurylys.document_processing import pipeline
from qurylys.extraction.llm.resolve import default_provider_factory
from qurylys.inference.budget import InMemoryLedger
from qurylys.jobs.pymupdf_runner import adapt, apply_llm_stage

pytestmark = pytest.mark.ollama

SYN = Path(__file__).resolve().parents[3] / "datasets" / "synthetic" / "contract_ru.pdf"


def test_local_model_fills_a_missing_field() -> None:
    base = Settings().ollama_base_url
    try:
        names = [m["name"] for m in httpx.get(f"{base}/api/tags", timeout=2).json()["models"]]
    except (httpx.HTTPError, KeyError, ValueError):
        pytest.skip("Ollama not running")
    model = os.environ.get("QURYLYS_OLLAMA_TEST_MODEL") or (names[0] if names else None)
    if not model:
        pytest.skip("no local Ollama models pulled")

    doc = pymupdf.open(SYN)  # type: ignore[no-untyped-call]
    page = doc[0]
    for r in page.search_for("Срок выполнения работ:"):
        page.add_redact_annot(r)
    page.apply_redactions()
    tmp = SYN.parent.parent.parent / "var" / "llmx_ollama_test.pdf"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    doc.save(tmp)

    try:
        result = pipeline.run(tmp, enable_ocr=False)
        out = adapt(result)
        assert not next(f for f in out.fields if f.field_name == "completion_deadline").found
        settings = Settings(extraction_llm_model_id=model, extraction_llm_timeout_s=300)
        factory = default_provider_factory(settings, ledger=InMemoryLedger())
        new = apply_llm_stage(result, out, tmp, factory)
    finally:
        tmp.unlink(missing_ok=True)
    # a small model may be wrong or silent; what must hold is the contract, not the answer
    for before, after in zip(out.fields, new.fields, strict=True):
        if before.found:
            assert after == before
        elif after.found:
            assert after.method == "llm"
            assert isinstance(after.evidence, tuple)
