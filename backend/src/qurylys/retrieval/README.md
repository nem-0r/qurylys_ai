# retrieval

Chunking, embeddings and the Qdrant index (ADR-006). Qdrant image `qdrant/qdrant:v1.15.4`
(tag verified to exist; client `qdrant-client` 1.20 works against it).

| File | Role |
|---|---|
| `embedder.py` | `Embedder` protocol, `E5Embedder` (multilingual-e5-small), `HashingEmbedder` test double |
| `chunking.py` | `Chunk`, clause-aware norm chunker, sliding window fallback, language detection |
| `store.py` | `QdrantIndex`, `build_filter` (project boundary), deterministic `point_id` |
| `eval.py` | Hit@k / Recall@k / MRR@5 on `datasets/norms/eval_queries.json` |

Commands (from `backend/`): `uv run python scripts/fetch_norms.py`,
`uv run python scripts/build_index.py --recreate`, `uv run python -m qurylys.retrieval.eval`.

## Design notes

- Collection per corpus (`norms`, `project_docs`); payload keyword indexes on `project_id`,
  `doc_id`, `language`, `index_version`. Point id = uuid5(doc_id, chunk_id, index_version), so
  re-indexing overwrites and a new `index_version` never collides.
- `project_docs` queries without `project_id` raise before reaching Qdrant; the project filter is
  always the first `must` condition. Norms are global and reject `project_id`.
- Norm text is stored in the Qdrant payload (no Postgres rows exist for norms). For `project_docs`
  use `QdrantIndex(store_text=False)` to keep text only in Postgres (ADR-006).
- Hybrid (sparse + dense) hook: marked in `QdrantIndex.ensure_collection`; not implemented.
- Embedding calls can emit a `LedgerEntry(purpose=EMBEDDING, is_hosted=False)` via `on_ledger`.

## Measured on this machine (real numbers, 2026-11-03)

Hardware: MacBook Air M2, 8 GB. torch 2.15.0 (PyPI), sentence-transformers 6.2.0,
model `intfloat/multilingual-e5-small` (470 MB on disk, 384-dim, float32), `torch.inference_mode`,
batch size 8, max_seq_length 512, normalized embeddings.

| Measurement | Value |
|---|---|
| First load incl. one-time download | ~86 s (network dependent) |
| Warm model load (mps) | 4.3 s in a fresh process; 9.7-10.8 s inside `build_index.py` |
| Peak process RSS (`ru_maxrss`, incl. torch import) | 692 MB (cpu), 806-857 MB (mps) |
| Throughput, 62 page-sized texts (~1150 chars), mps | 54 chunks/s |
| Indexing 4632 norm chunks (mean 490 chars), mps, embed + Qdrant upsert | 122 chunks/s (37.8 s) |
| Same, cpu | 32 chunks/s (145.3 s) |
| Single query embedding, warm, mps | ~25 ms (first call after load: ~320 ms) |
| Qdrant container memory with 4632 points | 285 MiB of 512 MiB limit |

psutil RSS readings were erratic on macOS (compressed memory, MPS), so `ru_maxrss` is reported.
Installed size in `.venv`: torch 579 MB, scipy 71 MB, transformers 55 MB, sklearn 31 MB,
qdrant_client 3 MB; model 470 MB in `~/.cache/huggingface`.

## Corpus

5 documents, 4632 chunks (see `datasets/norms/MANIFEST.md`): СП РК 5.01-101/102/103-2013,
СП РК 5.03-107-2013, НДЦС РК 8.01-08-2022. Median chunk 347 chars, max 1199.

## Retrieval eval (small self-built set, n=18; NOT a benchmark)

`datasets/norms/eval_queries.json`: 13 RU + 5 KK questions; relevant clauses chosen by one person
(Claude) reading the fetched text, with an evidence quote per query. Relevance is clause-level and
language-agnostic; hits are deduplicated to (doc_id, clause_id) before ranking. No tuning was done
on this set. With n=18 each query moves a metric by 5.6 points; differences are not significant.

| Subset | n | Hit@1 | Hit@3 | Hit@5 | Recall@1 | Recall@3 | Recall@5 | MRR@5 |
|---|---|---|---|---|---|---|---|---|
| All | 18 | 0.611 | 0.722 | 0.778 | 0.583 | 0.694 | 0.750 | 0.678 |
| RU | 13 | 0.692 | 0.769 | 0.846 | 0.654 | 0.731 | 0.808 | 0.746 |
| KK | 5 | 0.400 | 0.600 | 0.600 | 0.400 | 0.600 | 0.600 | 0.500 |

Misses: q07 (KK pile testing: not in top 30 deduplicated), q13 (formula for R ranked 14th: long
clause with formula noise), q18 (KK question against RU-only pricing text, rank 22), q09 rank 6,
q12 rank 5 (first relevant rank per query is in the eval JSON output).
Next steps if needed: hybrid BM25, cross-lingual query rewriting, larger reviewed eval set.
