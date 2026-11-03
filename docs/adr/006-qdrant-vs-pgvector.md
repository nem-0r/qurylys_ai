# ADR-006: Qdrant for vector retrieval

Status: Accepted (2026-11-03)

## Context
RAG over project documents and public building norms (RU/KZ). Need payload filtering (project_id, document_id, doc_type, language, index_version), hybrid search later, small RAM footprint. Target employer stack lists Qdrant/Milvus/Elasticsearch.

## Decision
Qdrant (docker, `rag` profile, 512 MB limit). Point id = `document_chunk.id`; PostgreSQL remains the source of truth for chunk text and evidence, Qdrant stores vectors + filter payload only. Sparse vectors for hybrid search only if retrieval eval shows benefit.

## Alternatives
pgvector (one less service, transactional with metadata, enough for this data size); Milvus (heavier); Elasticsearch (heavy, JVM).

## Consequences / risks
Extra container and dual-write consistency (reindex job rebuilds Qdrant from Postgres). At our scale pgvector would perform equally — the choice is partly for ecosystem experience; documented honestly.

## Reversibility
High: `retrieval` module hides the store behind a `VectorIndex` interface; pgvector adapter can be added and compared on the same eval set.
