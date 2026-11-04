# Performance measurements

All numbers below were measured on the machine described in section 2 by
`backend/scripts/benchmark_pipeline.py`; the raw samples (every individual repetition) are in
`docs/PERFORMANCE.json`. Nothing here is estimated. Where a statement is a hypothesis or a
suggestion rather than a measurement it is labelled as such.

Reproduce (from `backend/`, with `make up-rag` running and the `norms` collection indexed):

```sh
uv run python scripts/benchmark_pipeline.py --out ../docs/PERFORMANCE.json            # all sections, 5 reps
uv run python scripts/benchmark_pipeline.py --only pipeline,embed --reps 5            # subset
```

The full run takes about 6 minutes. The `api` and `research` sections create a throwaway
database `qurylys_bench` and use Redis db 5; both are removed afterwards (the dev database and
Redis db 0 are never touched). Child processes started for the API section (uvicorn on port 8011,
one Celery solo worker) are killed in a `finally` block.

## 1. Method

* Every measurement is repeated at least 5 times (`--reps 5`); HTTP and query-level
  measurements use 20 to 250 samples. Tables show **median / p95**. p95 is numpy linear
  interpolation; with n = 5 it is within one sample of the maximum, so read it as "slowest
  typical case", not as a tail estimate. Standard deviation, min, max and all samples are in the
  JSON.
* **Pipeline** (section 3.1): one fresh Python process per (document, mode, repetition) so peak
  RSS is per run and not a running maximum. Inside the process one untimed warm-up run is
  followed by one timed run. The runner is chosen by the production `get_runner()` through
  `QURYLYS_PIPELINE_ISOLATION=true|false`, so the isolated path is exactly what the worker uses
  (a fresh `python -m qurylys.jobs.isolation` child per document). Stage times are the
  `PipelineOutput.stage_timings` the worker stores (job stage names `inspect`, `text`, `ocr`,
  `extract`, `tables`). Wall time covers `runner.run()` only. "first call" is the untimed
  warm-up run (cold imports, regex compilation).
* **Peak RSS** is reported three ways because none alone is sufficient: `self`
  (`getrusage(RUSAGE_SELF)`, process lifetime including the warm-up), `children`
  (`RUSAGE_CHILDREN`, largest waited-for descendant), and `tree` (a 20 ms sampler summing RSS of
  the process and all descendants during the timed run; the best estimate of the concurrent
  footprint, but it can miss peaks shorter than 20 ms).
* **Embedding** (3.2): one process per device (`mps`, `cpu`); 128 passages sampled
  (seed 0) from the 4,632 norm chunks; production batch size 8, plus 32 for comparison; query
  latency is 50 queries x 5 passes = 250 calls after a warm-up.
* **Search** (3.3): live Qdrant v1.15.4 `norms` collection (4,632 points, dense + BM25 sparse),
  `QdrantIndex.search` exactly as production calls it, limit 5. The eval files contain only 28
  distinct queries (18 in `eval_queries.json`, 10 in `eval_queries_heldout.json`), so the 50
  queries are those 28 cycled in order (22 repeated); each mode is run 5 passes after a warm-up
  pass (250 samples). Query vectors are pre-computed for the pure search rows.
* **API** (3.4 to 3.6): real uvicorn (`--log-level warning`, single process, no reload) on port
  8011 and `httpx` with 20 sequential requests per endpoint after 3 warm-up requests. Upload
  latency is measured with **no worker running** so it is pure request cost. Afterwards a real
  Celery solo worker (started by the script) drains the 20 queued jobs, then job end-to-end time
  is measured as wall time from just before `POST .../documents` until `GET /jobs/{id}` (polled
  every 50 ms) reports a terminal status. Each repetition uses a new project (re-uploading the
  same bytes to one project is a 409 duplicate).
* **Research** (3.7): the committed `synthetic_pilot_v1` fixture, 90 planned calls, real
  Postgres, `MockLlm` (zero latency, so only the runner and database are measured),
  `execute_run` with a no-op sleep. 5 full runs; the dataset is re-imported each time.
  Per-call DB overhead = (total time - time inside the provider) / calls.

## 2. Environment

| Item | Value |
|---|---|
| Machine | MacBook Air `Mac14,2`, Apple M2, 8 cores (4P+4E reported as 8 physical), 8 GB unified memory |
| OS | macOS 27.0.1 (Darwin 27.0.0) |
| Python | 3.12.16 (uv venv), numpy 2.5.4 |
| Libraries | torch 2.15.0 (MPS available), sentence-transformers 6.2.0, pymupdf 2.1, celery 5.6.3, fastapi 0.162.0, uvicorn 0.54.0, tesseract 5.5.4 (`var/tessdata` = tessdata_best, kaz+rus+eng) |
| Embedding model | `intfloat/multilingual-e5-small`, 384 dims, cached locally |
| Docker | Docker 29.8.2; VM given 8 CPUs and 4.1 GB (`MemTotal` 4,106,604,544 B). Containers: postgres:17-alpine (limit 512 MB, 90 MB used), redis:7-alpine (192 MB, 34 MB), qdrant v1.15.4 (512 MB, 386 MB used) |
| Run date | 2026-11-04, full run started 05:33 local (embed section re-run once, inspect section added afterwards) |

**Other heavy processes were running; this was not a quiet machine.** `top -l 1` at the start
of the run showed `PhysMem: 7.46 GB used, 157 MB unused, 3.1 GB in the compressor`, swap
`13.2 GB used of 14.3 GB`, load average 2.4 to 3.8, and the largest resident processes were the
Docker VM (3.0 GB), several Chrome renderers (1.4 + 1.1 + 1.0 GB), Telegram (1.1 GB),
WindowServer (1.0 GB), a Codex renderer (0.9 GB) and Cursor (0.8 GB). Also running:
an unrelated dev Celery worker and uvicorn on port 8001 (idle), another uvicorn on 8000, and
several Next.js servers. CPU was about 80 % idle, so the CPU was mostly free, but memory was
saturated and the machine was swapping to a degree that a clean 8 GB laptop would not. The
repeated samples are tight (relative standard deviation mostly under 5 %), so the figures are
reproducible on this machine, but absolute values on an idle machine could be better, and any
memory-hungry step (torch, OCR) is the one most exposed to that swap pressure. See
`environment.top_start`, `top_end` and each section's `top` in the JSON.

Test inputs: `datasets/synthetic/*.pdf` (all single-page synthetic PDFs, 56 to 98 kB). They are
clean, vector-text renders and scanned rasters of vector text: an upper bound for real documents,
and a single page each, so none of the per-page scaling behaviour of long documents is covered.

## 3. Results

### 3.1 Pipeline per document: in-process vs subprocess isolation

Wall time per document, ms (median / p95, n = 5 each). "Overhead" is isolated minus in-process
median.

| Document | Pages | In-process | Isolated | Isolation overhead | Fields found |
|---|---|---|---|---|---|
| contract_ru | 1 | 12 / 13 | 522 / 528 | +510 | 7/7 |
| contract_kk | 1 | 12 / 12 | 515 / 521 | +503 | 7/7 |
| contract_mixed | 1 | 79 / 86 | 820 / 859 | +741 | 7/7 |
| boq_ru_grid | 1 | 124 / 169 | 870 / 873 | +746 | 8 BoQ lines |
| boq_ru_borderless | 1 | 118 / 134 | 871 / 919 | +753 | 8 BoQ lines |
| scan_ru (OCR) | 1 | 1,399 / 1,412 | 1,902 / 1,935 | +503 | 7/7 |
| scan_kk (OCR) | 1 | 1,054 / 1,077 | 1,555 / 1,587 | +501 | 7/7 |

(The BoQ documents have no contract fields: 0/7 found is expected. No stage errors in any run.)

Stage time inside the pipeline, ms (median), as recorded in `stage_timings`:

| Document | Mode | inspect | text | ocr | extract | tables |
|---|---|---|---|---|---|---|
| contract_ru | in-process | 3 | 4 | | 0 | |
| contract_ru | isolated | 6 | 5 | | 2 | |
| contract_mixed | in-process | 3 | 4 | | 0 | |
| contract_mixed | isolated | 6 | 4 | | 3 | |
| boq_ru_grid | in-process | 4 | 5 | | 0 | 115 |
| boq_ru_grid | isolated | 7 | 6 | | 3 | 346 |
| boq_ru_borderless | in-process | 4 | 5 | | 0 | 109 |
| boq_ru_borderless | isolated | 7 | 5 | | 3 | 362 |
| scan_ru | in-process | 1 | 0 | 1,396 | 0 | |
| scan_ru | isolated | 1 | 0 | 1,405 | 2 | |
| scan_kk | in-process | 1 | 0 | 1,051 | 0 | |
| scan_kk | isolated | 1 | 0 | 1,052 | 2 | |

Peak RSS, MB (median over 5 runs). `tree` is the sampled total footprint of the worker plus
its child during the timed run.

| Document | In-process self | In-process tree | Isolated: parent baseline | Isolated: child peak | Isolated tree |
|---|---|---|---|---|---|
| contract_ru | 126 | 126 | 91 | 122 | 212 |
| contract_kk | 126 | 126 | 91 | 122 | 212 |
| contract_mixed | 455 | 455 | 91 | 328 | 419 |
| boq_ru_grid | 493 | 493 | 91 | 367 | 431 |
| boq_ru_borderless | 493 | 492 | 91 | 366 | 445 |
| scan_ru | 314 (+ tesseract 230) | 483 | 91 | 309 | 511 |
| scan_kk | 313 (+ tesseract 228) | 465 | 91 | 308 | 540 |

For reference, the OCR language data loads inside the tesseract child; the `children` figure for
the in-process OCR rows is that tesseract process.

Cold-start cost (the untimed first call in a fresh in-process interpreter): contract 17 to 19 ms,
contract_mixed 306 ms, BoQ 350 to 361 ms, OCR 1.05 to 1.39 s (equal to steady state: no warm-up
effect there).

### 3.2 Embeddings (multilingual-e5-small)

128 passages, mean 126 tokens, median 92, p95 317, max 399 (none truncated at 512).

| Metric | mps | cpu |
|---|---|---|
| Throughput, batch 8 (production), passages/s, median / p95 | **176.6** / 178.4 | **75.5** / 76.0 |
| Throughput, batch 32, passages/s | 169.3 / 170.2 | 58.2 / 58.8 |
| Single-query latency, back-to-back calls, ms | 8.6 / 9.7 | **7.6** / 9.3 |
| Single-query latency, 5 ms idle between calls, ms | 17.3 / 18.6 | **8.0** / 9.4 |
| Single-query latency, 20 ms idle between calls, ms | 21.3 / 25.3 | **12.9** / 15.0 |
| Model load (cached weights, cold process), s | 8.2 | 7.8 |
| Peak RSS of the process (incl. torch import), MB | 917 | 1,106 |

* mps is 2.3x faster than cpu for batch indexing at batch size 8, and a batch of 32 is slower
  than 8 on both devices (the passages vary from 9 to 399 tokens, so a larger batch pads more).
* For a **single interactive query**, mps has no advantage and is worse when calls are not
  back-to-back: with 5 ms of idle time between calls its latency doubled (8.6 to 17.3 ms), while
  cpu stayed at about 8 ms. Both devices slow down at a 20 ms gap. The cause of the slowdown
  was not investigated (hypothesis: device clocks ramping down; unverified).
* The mps `RSS after load` field in the JSON (388 MB) is not a reliable memory figure: weights
  placed on the MPS device are not all counted in process RSS, and the machine was under memory
  pressure. Use the peak figure.

### 3.3 Retrieval against the live `norms` collection

4,632 points. Latency of `QdrantIndex.search` (limit 5, vectors precomputed), ms, 250 samples
each:

| Mode | Median | p95 |
|---|---|---|
| dense | 1.65 | 2.13 |
| sparse (BM25) | 1.42 | 2.26 |
| hybrid (RRF, current default) | **5.81** | 7.72 |
| embed query (mps) + dense | 17.2 | 19.5 |
| embed query (mps) + hybrid | 22.9 | 27.1 |

Hybrid is about 3.5x dense. Where the time goes (separate measurement of the same operations
hybrid performs, median ms): dense round trip with `limit=50` and payload 2.84; sparse round
trip with `limit=50` and payload 2.26; building 100 `SearchHit` models 0.29; BM25 query encoding
0.16; client-side RRF fusion 0.03. These sum to 5.6 ms against 5.81 measured, so the
hybrid cost is the two **sequential** Qdrant round trips plus the 50-hit payload transfer
(`limit=50` with payload costs 2.84 ms against 1.63 ms without payload and 1.71 ms at
`limit=5`). The fusion itself is negligible.

In the user-visible rows, embedding the query dominates: 17 to 23 ms in total, of which Qdrant
is 2 to 6 ms. The `embed + search` rows are larger than embed plus search measured separately
(8.6 + 1.65 = 10.3 against 17.2) for the reason shown in 3.2: the mps query embedding slows down
when it is interleaved with other work.

### 3.4 API latency (uvicorn on 127.0.0.1:8011, 20 sequential requests)

| Endpoint | Median ms | p95 ms | Min / max ms |
|---|---|---|---|
| `GET /health` (liveness, no dependencies) | 0.7 | 0.7 | 0.6 / 0.8 |
| `GET /health/ready` (Postgres + Redis) | 4.0 | 4.3 | 3.7 / 4.4 |
| `POST /api/v1/projects` | 3.0 | 4.1 | 2.9 / 17.8 |
| `POST /api/v1/projects/{id}/documents` (contract_ru.pdf, 56 kB, no worker) | **281.8** | 301.1 | 272.5 / 440.3 |
| `GET /api/v1/documents/{id}/fields` (processed contract_ru, 4.3 kB) | 5.8 | 6.7 | 5.2 / 14.3 |

The upload is 100 times slower than any other endpoint. The cause is the upload-time PDF
inspection, which `documents.service._inspect_pdf` runs in a fresh isolated Python child per
upload when `pipeline_isolation` is on. Measured directly on the same file
(`inspect` section, n = 20): `inspect_pdf()` in-process 0.6 ms, through `run_isolated("inspect")`
**262.9 ms** (p95 298; identical for boq_ru_grid: 262.7 ms). That child spawn accounts for about
263 of the 282 ms request. Resident memory of the uvicorn process after the HTTP run was 233 MB.

### 3.5 Job end-to-end (upload to terminal status), real Celery solo worker

Median / p95 ms over 5 jobs, polling every 50 ms. The worker was started with
`QURYLYS_PIPELINE_ISOLATION` true or false; the **API process stayed isolated in both rows**, so
the 263 ms isolated upload inspection is in every number (it is not part of the worker setting).

| Document | Worker isolated | Worker in-process | Difference | Terminal status |
|---|---|---|---|---|
| contract_ru | 885 / 901 | 351 / 461 | +534 | COMPLETED x10 |
| boq_ru_grid | 1,208 / 1,375 | 490 / 650 | +718 | COMPLETED x10 |
| scan_ru (OCR) | 2,264 / 2,312 | 1,810 / 1,923 | +454 | COMPLETED x10 |

Peak worker-tree RSS during these runs (worker + isolated child), MB: contract_ru 262 isolated
vs 153 in-process; boq_ru_grid 509 vs 517; scan_ru 677 vs 748.

Decomposition for contract_ru with an in-process worker: 351 ms total, of which about 282 ms
is the upload request (isolated inspection) and 12 ms the pipeline; the remaining roughly 55 ms
is enqueue, broker pickup, database writes and the 50 ms polling granularity.

Queue throughput: with the worker off, 20 contract_ru uploads were queued; after the worker
started (boot to "ready": 0.63 s) it drained all 20 in **11.18 s = 1.79 jobs/s (559 ms per
job)**, all COMPLETED, worker-tree peak RSS 271 MB. That is the pipeline's 522 ms isolated
runtime plus about 37 ms of per-job database and acknowledgement work.

### 3.6 Validation of a project with a contract and a BoQ

Inputs: `contract_ru.pdf` + `boq_ru_arith_error.pdf` (8 BoQ lines, both jobs COMPLETED).
`POST /api/v1/projects/{id}/validate`, one request each, over HTTP:

| Run | n | Median ms | p95 ms |
|---|---|---|---|
| First validation of a project (creates findings) | 5 | 36.4 | 62.7 |
| Repeat validation (carry-over of unchanged findings) | 10 | 27.4 | 43.0 |

Result: 2 findings (1 arithmetic mismatch, 1 requires-review). Validation is cheap at this size.
It is a handful of SQL round trips plus pure Decimal rules; scaling with hundreds of BoQ
rows was not measured.

### 3.7 Research runner throughput (MockLlm, 90-call pilot)

| Metric | Median | p95 / note |
|---|---|---|
| Whole run, 90 calls | 0.565 s | 0.610 s |
| Throughput | **159.4 calls/s** | min 146.1 |
| DB overhead per call | **6.25 ms** | 6.75 ms |
| Gap between consecutive provider calls | 6.03 ms | 7.47 ms |
| SQL statements per call | 6.2 | (counted via SQLAlchemy events) |
| Time inside the mock provider (whole run) | 2 ms | negligible |

All 5 runs ended `completed` with 90 terminal calls. With a zero-latency provider the runner is
bound by its own database work: about 6 statements per call across several short transactions
(status check, claim, attempt bump, terminal write plus ledger row), 6 ms in total. A real model
call (not measured here) would have to take well over 300 ms for this overhead to fall below
2 % (simple arithmetic: 6.25 / 300); the result is a bound on runner overhead, not a throughput
prediction for any real model.

## 4. Interpretation

1. **Subprocess isolation costs a roughly constant 0.5 s per document**, independent of document
   content (501 to 510 ms for contracts and OCR scans), because each document starts a new
   interpreter and re-imports PyMuPDF and the extraction rules. It grows to 0.74 to 0.75 s for
   documents that go through the table code (BoQ, and `contract_mixed`). Against a 12 ms
   pipeline that is a 43x slowdown for text-layer contracts; against a 1.4 s OCR job it is
   +36 %. Isolation is a security control (findings #7 and #9 in `docs/SECURITY_HARDENING.md`),
   so this is a price, not a bug, but it dominates every small-document number in this report.
2. **Stage times are small and stable**: inspect, text and rules are each under 10 ms for these
   documents. Only two stages matter: `ocr` (1.05 to 1.40 s per page, 99 % of the OCR job) and
   `tables` (110 to 120 ms warm, 350 ms in a cold child).
3. **Memory.** A text-layer contract needs about 125 MB in-process, but a BoQ or any page that
   reaches the table code needs about 490 MB in-process (367 MB for the isolated child). OCR adds
   a ~230 MB tesseract process on top of a ~310 MB Python process (tree total about 480 to 540
   MB). On an 8 GB machine that is already swapping (section 2) one worker is fine, but
   concurrent OCR workers plus torch (0.9 to 1.1 GB) would not be.
4. **mps vs cpu**: mps is the right device for bulk indexing (2.3x) and the wrong default for
   interactive single-query embedding (equal when back-to-back, 2x slower with small idle gaps).
5. **Search is not the bottleneck.** Even hybrid is 5.8 ms; the query embedding (8 to 17 ms) is
   larger, and any LLM call is orders of magnitude larger.
6. **The API is fast except for upload**, which is limited by the isolated inspection child.
7. **The research runner is database-bound** at about 160 calls/s with a free provider; real
   providers will make it provider-bound.

## 5. Bottlenecks found (evidence above; no application code was changed)

| # | Finding | Evidence | Cost |
|---|---|---|---|
| B1 | A fresh interpreter is spawned for every upload inspection and every pipeline run | `run_isolated("inspect")` 262.9 ms vs `inspect_pdf` 0.6 ms; pipeline +501 to +510 ms | 263 ms per upload, about 0.5 s per document |
| B2 | Processing `contract_mixed` imports onnxruntime (ad hoc `sys.modules` check, not stored in the JSON; probably via PyMuPDF `find_tables`, not verified) and the table code raises RSS by about 200 to 360 MB | `contract_mixed` first call 306 ms and 455 MB in-process vs 19 ms and 126 MB for `contract_ru`; BoQ 493 MB | every isolated child pays this import again: 820 to 871 ms per document vs 522 for plain contracts |
| B3 | Hybrid search makes two sequential Qdrant round trips with `limit=50` and the full chunk text payload for all 100 candidates, although only the top 5 are returned | breakdown in 3.3: 2.84 + 2.26 ms; payload alone costs +1.2 ms per leg | hybrid 5.8 ms vs 1.65 ms dense; small in absolute terms |
| B4 | mps query embedding is slow when calls are spaced out | 17.3 ms at a 5 ms gap vs 8.0 ms on cpu | +9 ms per interactive query if the embedder runs on mps |
| B5 | Every process that embeds loads the model for 7.8 to 8.2 s and 0.9 to 1.1 GB | section 3.2 | cold start of any process that first embeds |
| B6 | Research runner issues about 6 SQL statements in several short transactions per call | 6.2 statements per call, 6.25 ms | only relevant for very fast providers |

Suggested remedies, **not implemented and not measured** (they are options to evaluate, owned by
the people who own those modules): for B1 and B2, a long-lived pre-warmed supervised child (a
small pool, or a fork server created after the heavy imports) that still applies the same
RLIMIT/wall-clock limits per job, and avoiding the table import for pages without a ruled
table; for B3, request only ids and scores for the 50 candidates and fetch payload for the final
top-k, or send both queries in one batch call; for B4, default the embedder to cpu for the
query path and mps for indexing.

## 6. Caveats

* Single-page synthetic documents; real multi-page contracts and scans will scale per page
  (OCR is about 1.0 to 1.4 s per page here), but that was not measured.
* One machine, memory-saturated and swapping, with other dev servers running (section 2).
* p95 over 5 samples is nearly the maximum. HTTP and search rows have 20 and 250 samples.
* RSS tree sampling has 20 ms resolution; `getrusage` children values on macOS are the largest
  single waited-for descendant, not a sum.
* The research number uses a zero-latency mock; it says nothing about any real model.
* Embedding and search rows were produced in separate processes (search used mps for the query
  vectors). The embed section was re-run once to add the idle-gap rows; that is why the
  throughput numbers are the second run (the first run gave 176.2 / 75.5-76.3 passages/s, within
  1 %).

## 7. Future considerations (not measured, not claims)

These are open questions for hardware or serving stacks this project does not run today. No
number below has been measured, and none should be read as a prediction.

* **GPU server.** The measured costs that would change character are OCR (a CPU-bound
  tesseract process here), bulk embedding (mps already gives 2.3x over cpu on this machine; a
  datacentre GPU could widen that, and large batches would then amortise padding better than
  they do here), and torch/model load time. Costs that a GPU would not touch: the interpreter
  spawn per isolated job (B1, B2), the HTTP/Postgres round trips, and the research runner's
  database work (B6). A GPU-side OCR engine would also change the accuracy trade-off documented
  in `docs/OCR_BENCHMARK.md`, which would need re-measuring.
* **vLLM (or another batching inference server) for the LLM stages.** The current research
  numbers measure only runner overhead against a mock. With a batching server the question
  becomes how many concurrent in-flight calls the runner can keep open: today `execute_run`
  issues calls strictly one after another within a run, so a server that benefits from
  concurrency would be under-used until the runner (or the Celery batching) issues parallel
  calls. Whether that is compatible with the runner's fencing and ordering guarantees would have
  to be designed and measured; the per-call 6 SQL statements would then become a contention
  point on Postgres rather than a fixed overhead.
* **Ray (or a similar distributed task layer).** The pipeline is one task per document and the
  worker is a single Celery solo process (about 1.8 jobs/s for small contracts here, bounded by
  B1). Scaling out is currently "start more worker processes" (see `docs/DEV_SETUP.md`). A
  distributed layer would only help once the per-document cost is dominated by pages (OCR)
  rather than start-up, and each worker would still need the same isolation limits; memory per
  worker (0.3 to 0.7 GB measured) is what would bound the number of workers per node.
* **A quiet, larger machine** would remove the swap pressure noted in section 2 and make the
  mps/cpu and RSS rows easier to interpret; re-running this script there is a one-line change.

## 8. After optimisation (B1 upload inspection, B2 onnxruntime)

Method identical to sections 1 to 4: `backend/scripts/benchmark_pipeline.py --only pipeline,inspect,api`,
5 repetitions (20 for inspect and HTTP), fresh child per pipeline sample, medians. "Before" was
re-measured on the unmodified code immediately before the change (same machine state, same session),
not copied from section 1, because the machine is memory-saturated and absolute numbers drift
(e.g. isolated inspect was 262.9 ms in section 3 and 279 ms to 302 ms in this re-run). Raw output
of both runs was kept outside the repo; `docs/PERFORMANCE.json` was not overwritten.

### 8.1 What changed

* **B1, upload inspection.** `run_isolated("inspect", ...)` now uses a small pool (at most 2 idle)
  of long-lived workers (`jobs/inspect_worker.py`, started as `python -I inspect_worker.py`). The
  worker imports only the standard library and PyMuPDF (verified by a test: no `qurylys`,
  `onnxruntime`, `torch`, `pydantic`). Protocol: one JSON line each way; the reply travels over a
  private dup of stdout (fd 1 is redirected to stderr), the parent accepts only a strict
  `{encrypted: bool, page_count: int}` (4 KiB cap) and rejects anything else. The caller
  (`documents.service._inspect_pdf`) is unchanged. Full **pipeline** runs are not pooled: each job
  still gets a fresh child.
* **B2, onnxruntime.** Cause established with `sys.modules` before/after and the PyMuPDF source:
  `import pymupdf` does not load it; `page.find_tables()` (default `use_layout=True`) calls
  `page.get_layout()`, which lazily imports `pymupdf.layout` (installed as a dependency of
  `pymupdf-layout`/`pymupdf4llm`), which loads onnxruntime and the layout model. With
  `use_layout=True` PyMuPDF also returns an empty table finder when the layout model sees no table.
  `tables/extract.py` now calls `page.find_tables(use_layout=False)`. Equivalence check: table
  objects (`repr` of `extract_tables(...).tables`, 18,723 characters in total) were compared for all
  16 non-corrupt synthetic documents with layout on and off: identical. BoQ golden tests pass
  unchanged. Caveat: only synthetic documents were compared; on real ruled tables the layout model
  could have added or dropped candidates, and extraction is now also independent of whether the
  optional layout package is installed (previously it was not).

### 8.2 Security trade-off of worker reuse

Isolation properties kept per task: wall-clock timeout enforced by the parent with SIGKILL of the
worker's process group; CPU budget (RLIMIT_CPU soft limit re-armed per task as CPU used so far plus
`cpu_s`, SIGXCPU kills the worker); RLIMIT_AS set once at start (enforced on Linux, not on macOS,
same as before); cancel poll. New risk: state leakage between two tasks served by one process (a
heap corrupted by a hostile file without crashing, or a leak). Mitigations: the worker is killed
and replaced after any error reply, timeout, cancel, crash, malformed or oversized reply, and
after every 50 successful tasks (`QURYLYS_INSPECT_WORKER_MAX_TASKS`); idle workers expire after
120 s and at process exit; a forked parent never reuses inherited pipes; the worker holds no
secrets and receives only a path. Residual risk, stated plainly: a file that silently corrupts the
worker could skew the page count of the next upload handled by the same worker (at most 49 more).
The real parse of the document still happens in a fresh child during the job and the upload path
only uses the count for admission checks.

### 8.3 Numbers (median ms; before -> after; p95 in brackets where useful)

Upload inspection (`section_inspect`, n=20): isolated call, `contract_ru` 279.4 -> 0.3 (p95
290.7 -> 4.0, the 4.0 is the first call spawning the worker); `boq_ru_grid` 301.6 -> 0.3 (313.1 ->
0.3). In-process call is 1.0 and 1.1 -> 0.6 and 0.7 (noise). First call on a cold pool measured
at about 69 ms (spawn plus pymupdf import) against about 263 ms for the old fresh child.

HTTP (n=20) `POST upload (contract_ru.pdf)`: 282.5 -> 7.9 (p95 320.7 -> 22.3). Other endpoints
unchanged within noise (`GET /health` 0.6 -> 0.6, `GET fields` 8.8 -> 9.9).

Job end to end, upload to terminal state (n=5), isolation on: `contract_ru` 879.3 -> 613.2;
`boq_ru_grid` 1276.1 -> 608.0 (tables stage 372 -> 15); `scan_ru` 2347.2 -> 2021.9 (OCR bound).
Isolation off: `contract_ru` 354.4 -> 81.2; `boq_ru_grid` 516.2 -> 75.2 (tables stage 107 ->
14); `scan_ru` 1923.4 -> 1508.3.

Pipeline, fresh process per sample (n=5), wall of the second (warm) run, and RSS of the process
tree peak:

| document | mode | wall before -> after | first call before -> after | tree RSS MB before -> after |
|---|---|---|---|---|
| contract_ru | in-process | 13.1 -> 12.2 | 18.3 -> 17.4 | 125.9 -> 125.9 |
| contract_ru | isolated | 528.0 -> 523.0 | 524.8 -> 524.9 | 198.9 -> 212.6 |
| contract_mixed | in-process | 87.9 -> 17.3 | 339.9 -> 24.4 | 455.7 -> 126.8 |
| contract_mixed | isolated | 929.8 -> 522.2 | 917.5 -> 524.7 | 386.0 -> 207.5 |
| boq_ru_grid | in-process | 143.7 -> 22.5 | 397.4 -> 30.8 | 495.6 -> 128.4 |
| boq_ru_grid | isolated | 1017.9 -> 523.1 | 1013.9 -> 524.6 | 417.1 -> 214.9 |
| boq_ru_borderless | in-process | 130.2 -> 18.5 | 381.1 -> 26.0 | 494.0 -> 127.5 |
| boq_ru_borderless | isolated | 979.2 -> 520.0 | 966.8 -> 524.6 | 414.2 -> 214.1 |
| scan_ru | isolated | 1989.1 -> 1893.7 | 1948.8 -> 1903.7 | 478.4 -> 540.7 |
| scan_kk | isolated | 1638.5 -> 1552.8 | 1623.2 -> 1560.6 | 519.4 -> 492.9 |

Reading: the onnxruntime import was the whole difference between plain and table-bearing
documents; in-process BoQ went from 130 to 144 ms down to 18 to 23 ms and about 495 MB down to
about 128 MB. Isolated pipeline now costs a flat about 520 ms for every text document, which is
the fresh-child cost (B1 for the pipeline) that this change deliberately does not touch.
Scanned documents are OCR bound and moved by 3 to 5 % (within run-to-run noise of this machine).

### 8.4 Caveats

* Same single, memory-saturated machine; 5-sample p95 is close to the maximum.
* The tree-RSS sample for `contract_ru` isolated rose by about 14 MB and `scan_ru` by 62 MB; those
  documents were not changed by B2 and the difference is within the spread of this machine, not a
  claim of regression. `api_rss_mb_after_http` went 189 to 292 MB in this run; that figure
  includes the idle inspect worker process tree and was not investigated further.
* The saving applies to the upload request only while a warm worker exists (idle expiry 120 s);
  the first upload after idle pays about 69 ms for the spawn.
* The remaining B1 cost (about 520 ms fresh child per pipeline run) is not addressed.
