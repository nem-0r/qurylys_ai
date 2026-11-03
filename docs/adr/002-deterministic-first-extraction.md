# ADR-002: Deterministic-first extraction

Status: Accepted (2026-11-03)

## Context
LLMs hallucinate values and cannot be trusted for arithmetic; many fields have predictable formats.

## Decision
Pipeline order: PDF text layer -> regex/parsers -> geometry -> OCR -> LLM/VLM only for unresolved fields. All arithmetic uses Decimal. Every field stores method and evidence.

## Alternatives
LLM-everything (simple but unverifiable, costly).

## Consequences / risks
More code paths; rules need maintenance per template.

## Reversibility
High.
