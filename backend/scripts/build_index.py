"""Chunk, embed and index the downloaded norms (var/norms/*.json) into Qdrant `norms`.

Usage (from backend/): uv run python scripts/build_index.py [--recreate] [--device cpu|mps]
Requires: docker compose -f infra/docker-compose.yml --profile rag up -d qdrant
"""

from __future__ import annotations

import argparse
import contextlib
import json
import resource
import time
from pathlib import Path

from qurylys.retrieval import bm25
from qurylys.retrieval.chunking import Corpus, chunk_norm_pages
from qurylys.retrieval.embedder import E5Embedder
from qurylys.retrieval.store import QdrantIndex

NORMS_DIR = Path(__file__).resolve().parents[2] / "var" / "norms"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--recreate", action="store_true")
    ap.add_argument("--device", default=None)
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--url", default="http://localhost:6333")
    args = ap.parse_args()

    chunks = []
    for path in sorted(NORMS_DIR.glob("*.json")):
        meta = json.loads(path.read_text("utf-8"))
        chunks += chunk_norm_pages(
            [(p["page_no"], p["text"]) for p in meta["pages"]],
            doc_id=meta["doc_id"],
            title=f"{meta['number']} {meta['title']}",
        )
    print(f"{len(chunks)} chunks from {len(list(NORMS_DIR.glob('*.json')))} documents")

    emb = E5Embedder(device=args.device, batch_size=args.batch_size)
    avgdl = bm25.avg_doc_length(c.text for c in chunks)
    print(f"BM25 avgdl={avgdl:.1f} tokens")
    index = QdrantIndex(url=args.url, avgdl=avgdl)
    if args.recreate:
        with contextlib.suppress(Exception):
            index.drop_collection(Corpus.NORMS)
    index.ensure_collection(Corpus.NORMS, emb.dim)

    t0 = time.perf_counter()
    emb.load()
    load_s = time.perf_counter() - t0
    t1 = time.perf_counter()
    done = 0
    for i in range(0, len(chunks), 64):
        part = chunks[i : i + 64]
        index.upsert(part, emb.embed_documents([c.text for c in part]))
        done += len(part)
        if (i // 64) % 10 == 0:
            print(f"  {done}/{len(chunks)}", flush=True)
    dt = time.perf_counter() - t1
    peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6  # bytes on macOS
    print(
        f"device={emb.device} load={load_s:.1f}s embed+upsert={dt:.1f}s "
        f"({len(chunks) / dt:.1f} chunks/s) peak_rss={peak_mb:.0f} MB "
        f"points_in_qdrant={index.count(Corpus.NORMS)}"
    )


if __name__ == "__main__":
    main()
