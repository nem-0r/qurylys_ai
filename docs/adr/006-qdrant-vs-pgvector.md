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

## Update (2026-11-04)
Hybrid search (dense E5 + BM25 sparse vectors, fused client-side with RRF k=60) was added in
`ff21fe7`, as the Decision above allowed once the retrieval eval showed a benefit. Its decision rule was
"not worse on held-out", declared before the hybrid runs. Results, MRR@5 dense -> hybrid:

- Held-out (n = 10, written before any hybrid run): 0.850 -> 0.925 (Hit@5 0.900 -> 1.000).
- Dev (n = 18): 0.678 -> 0.713 (Hit@5 0.778 -> 0.833).

These sets are small, labelled by one person, and the differences are not statistically significant.
Hybrid is the default (`store.DEFAULT_MODE = "hybrid"`). Sparse vectors are stored as named vectors in
the `norms` collection, which was rebuilt. Source: [`backend/src/qurylys/retrieval/README.md`](../../backend/src/qurylys/retrieval/README.md).

The pgvector comparison remains open: no pgvector adapter exists, so the Consequences section above is
still untested.
