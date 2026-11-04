# retrieval

Chunking, embeddings and the Qdrant index (ADR-006). Qdrant image `qdrant/qdrant:v1.15.4`
(tag verified to exist; client `qdrant-client` 1.20 works against it).

| File | Role |
|---|---|
| `embedder.py` | `Embedder` protocol, `E5Embedder` (multilingual-e5-small), `HashingEmbedder` test double |
| `chunking.py` | `Chunk`, clause-aware norm chunker, sliding window fallback, language detection |
| `store.py` | `QdrantIndex` (dense / sparse / hybrid search), `build_filter` (project boundary), deterministic `point_id` |
| `bm25.py` | RU/KK tokenizer + heuristic stemmer, BM25 sparse-vector encoding |
| `hybrid.py` | Reciprocal Rank Fusion (k=60) |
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
- Collection layout v2: named vectors `dense` (E5, cosine) + `bm25` (sparse, `Modifier.IDF`). An index built
  with the older unnamed-vector layout must be rebuilt: `build_index.py --recreate`.
- Hybrid search (default, `store.DEFAULT_MODE`): dense and BM25 sub-queries (top 50 each, same filter)
  fused client-side with RRF. `mode="dense"|"sparse"|"hybrid"` selects per call; `query_text` is required
  for sparse/hybrid (a call with only a vector and no mode falls back to dense). Per-language RRF weights
  exist (`QdrantIndex(lang_weights={"kk": (dense_w, sparse_w)})`) and are OFF and unevaluated.
- BM25 via Qdrant sparse vectors: Qdrant v1.15 / client 1.20 have no BM25 text inference without
  Cloud Inference or `fastembed` (not installed; no `uv add`). So `bm25.py` stores
  `tf*(k1+1)/(tf+k1*(1-b+b*dl/avgdl))` (k1=1.2, b=0.75) per term id (`crc32`) and Qdrant multiplies by IDF
  (`ln(1+(N-n+0.5)/(n+0.5))`) at query time. `avgdl` is a fixed constant per build (`build_index.py`
  computes it from the norms: ~one number for the whole index, not updated incrementally). Qdrant's IDF is
  collection-wide, so for `project_docs` it is computed over all projects (a statistic only; results are
  still filtered by project).
- Tokenizer: casefold, ё->е, PDF font-artefact repair, Kazakh letters kept, clause numbers (`5.2.1`,
  `5.01-101-2013`) kept whole, small RU/KK stoplist, language-agnostic suffix stripper (HEURISTIC, no
  dictionary, up to 2 passes, stem >= 3 letters). Known flaw: over-stems some words
  (`фундаменты`->`фунда` but `фундаментов`->`фундамент`, `грунты`->`грун`).
- RRF `k=60` (Cormack et al. 2009 default), chosen a priori, not tuned. Fusion is client-side because the
  server-side RRF of v1.15.4 has a fixed k and we want identical code for all three modes.
- The project boundary is unchanged: `build_filter` runs first in `search()` for every mode, once, and the
  same filter object goes to both sub-queries; `project_docs` without `project_id` raises before any
  request (unit-tested with a recording fake client for all three modes).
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

## Retrieval eval (small self-built sets; NOT a benchmark)

Sets: `datasets/norms/eval_queries.json` (dev, n=18: 13 RU + 5 KK) and
`datasets/norms/eval_queries_heldout.json` (held-out, n=10: 5 RU + 5 KK). Relevant clauses were chosen by
one person (Claude) reading the fetched text, with an evidence quote per query; relevance is clause-level and
language-agnostic; hits are deduplicated to (doc_id, clause_id) before ranking. Run:
`uv run python -m qurylys.retrieval.eval --queries ../datasets/norms/eval_queries.json ../datasets/norms/eval_queries_heldout.json`.

Protocol (2026-11-04): the 10 held-out queries and their relevant clauses were written (from the corpus text,
see evidence fields) BEFORE any sparse/hybrid number was computed. One configuration was declared up front
(BM25 k1=1.2, b=0.75, 2-pass stemmer, RRF k=60, top-50 per ranker, equal weights) and is the PRIMARY result
below; nothing was tuned on either set. The only other variant run is listed separately. The dense
numbers are identical to the earlier baseline (n=18: Hit@5 0.778, MRR@5 0.678), i.e. the new named-vector layout
did not change dense retrieval.

### Dev set (n=18)

| Mode | Subset | n | Hit@1 | Hit@3 | Hit@5 | Recall@5 | MRR@5 |
|---|---|---|---|---|---|---|---|
| dense | All | 18 | 0.611 | 0.722 | 0.778 | 0.750 | 0.678 |
| dense | RU | 13 | 0.692 | 0.769 | 0.846 | 0.808 | 0.746 |
| dense | KK | 5 | 0.400 | 0.600 | 0.600 | 0.600 | 0.500 |
| sparse | All | 18 | 0.611 | 0.722 | 0.722 | 0.722 | 0.657 |
| sparse | RU | 13 | 0.692 | 0.846 | 0.846 | 0.846 | 0.756 |
| sparse | KK | 5 | 0.400 | 0.400 | 0.400 | 0.400 | 0.400 |
| hybrid | All | 18 | 0.611 | 0.833 | 0.833 | 0.833 | 0.713 |
| hybrid | RU | 13 | 0.692 | 0.923 | 0.923 | 0.923 | 0.795 |
| hybrid | KK | 5 | 0.400 | 0.600 | 0.600 | 0.600 | 0.500 |

### Held-out set (n=10)

| Mode | Subset | n | Hit@1 | Hit@3 | Hit@5 | Recall@5 | MRR@5 |
|---|---|---|---|---|---|---|---|
| dense | All | 10 | 0.800 | 0.900 | 0.900 | 0.900 | 0.850 |
| dense | RU | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| dense | KK | 5 | 0.600 | 0.800 | 0.800 | 0.800 | 0.700 |
| sparse | All | 10 | 0.900 | 0.900 | 0.900 | 0.900 | 0.900 |
| sparse | RU | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| sparse | KK | 5 | 0.800 | 0.800 | 0.800 | 0.800 | 0.800 |
| hybrid | All | 10 | 0.900 | 0.900 | 1.000 | 1.000 | 0.925 |
| hybrid | RU | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| hybrid | KK | 5 | 0.800 | 0.800 | 1.000 | 1.000 | 0.850 |

Variant (reported for completeness, NOT chosen): stemmer limited to 1 pass (`bm25.STEM_PASSES=1`, reindexed
into a scratch collection). Dev: sparse MRR@5 0.685 / Hit@5 0.722, hybrid MRR@5 0.687 / Hit@5 0.833
(KK hybrid MRR@5 0.440). Held-out: sparse MRR@5 0.920 / Hit@5 1.000, hybrid MRR@5 0.925 / Hit@5 1.000.
Primary (2-pass) stays as declared.

### Reading the numbers

- Hybrid is not worse than dense on either set (MRR@5 0.713 vs 0.678 dev; 0.925 vs 0.850 held-out), so it is
  the default (`store.DEFAULT_MODE = "hybrid"`). The decision rule was "not worse on held-out".
- The gain is mostly Hit@3/Hit@5 (dev 0.722->0.833 @3, held-out 0.900->1.000 @5), not Hit@1 (unchanged on
  dev, +0.1 on held-out). Sparse alone is competitive on RU and weaker on KK (dev KK Hit@5 0.400 vs dense
  0.600); fusion recovers the dense KK level and lifts RU.
- Unchanged hard misses: dev q07 (KK pile testing) and q18 (KK question against RU-only text) stay out of the
  top 5 in every mode; q13 (formula for R) is rank 18 in hybrid. BM25 does not fix cross-lingual or
  formula-noise cases. Held-out h09 (OCR-garbled KK clause): dense rank 9, sparse 6, hybrid 4.
- Overfitting / significance caveats: n=18 and n=10 -> one query moves a metric by 5.6 and 10 points;
  none of these differences is statistically significant. Several relevant clauses were found by reading
  the same corpus the index covers, queries are single-annotator, and five of the ten held-out queries
  (RU) are saturated at 1.000 in every mode, so they do not discriminate. The dev set was already seen
  before this work (dense baseline) and the 2-pass stemmer's flaw was noticed from a unit test, not
  tuned away. A larger, independently reviewed set is needed before claiming a real hybrid gain.
- Latency/footprint were not re-measured; hybrid issues two Qdrant queries per search.
