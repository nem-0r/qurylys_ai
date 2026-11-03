# ADR-005: Redis as Celery broker

Status: Accepted (2026-11-03)

## Context
RabbitMQ costs extra RAM; single worker locally.

## Decision
Celery with Redis broker, acks_late, task idempotency via DB unique constraints. Job state lives in PostgreSQL, not in the broker.

## Alternatives
RabbitMQ (more robust delivery semantics, +RAM); Postgres-based queue (fewer deps, less ecosystem).

## Consequences / risks
Redis visibility-timeout redelivery means tasks MUST be idempotent.

## Reversibility
High: broker URL swap to RabbitMQ.
