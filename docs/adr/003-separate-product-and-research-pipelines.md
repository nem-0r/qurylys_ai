# ADR-003: Separate product and research pipelines

Status: Accepted (2026-11-03)

## Context
Research must isolate terminology effects from OCR errors.

## Decision
Path A (verified text, frozen config) and Path B (end-to-end from PDF) share schemas and scoring code but have separate tables/runs and are never aggregated together.

## Alternatives
Single pipeline (confounded results).

## Consequences / risks
Some duplication of runner code.

## Reversibility
Low after experiments run: frozen protocol.
