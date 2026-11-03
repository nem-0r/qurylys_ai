# ADR-004: Ollama local with optional hosted providers

Status: Accepted (2026-11-03)

## Context
No GPU, no mandatory paid services; budget ~$20 for hosted calls.

## Decision
LlmProvider/VisionProvider interfaces with mock, ollama and hosted adapters. Hosted is opt-in per project/experiment, with a hard budget guard. One local model loaded at a time.

## Alternatives
Hosted-only (privacy, cost); local-only (weak Kazakh quality).

## Consequences / risks
Must benchmark each provider; behaviour differs.

## Reversibility
High.

## Implementation note (2026-11-04)
Implemented as `MockLlm` plus one `OpenAICompatibleLlm` that serves both Ollama and hosted OpenAI-compatible endpoints (no separate Ollama/hosted classes). `VisionProvider` is not implemented. The budget guard records every attempt in `llm_call_ledger`; the default cap is 3 USD (`QURYLYS_HOSTED_LLM_BUDGET_USD`).
