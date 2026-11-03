# ADR-001: Modular monolith

Status: Accepted (2026-11-03)

## Context
Single developer, 1-month timeline, 8 GB laptop.

## Decision
One FastAPI app with strict module boundaries (projects, documents, processing, extraction, validation, inference, retrieval, agents, research, evaluation) plus Celery workers. Model runtime (Ollama/hosted) is an external process.

## Alternatives
Microservices (operational overhead, no scaling need); single script (unmaintainable).

## Consequences / risks
Modules must not import each other's internals; enforced by review. One deploy unit.

## Reversibility
High: modules can be extracted to services later.
