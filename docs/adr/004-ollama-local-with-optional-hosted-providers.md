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
