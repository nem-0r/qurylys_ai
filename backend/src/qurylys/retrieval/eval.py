"""Retrieval evaluation: Hit@k, Recall@k, MRR@k on a clause-level relevance set.

Hits are de-duplicated to ``(doc_id, clause_id)`` before ranking (a clause split into several
chunks, or present in both Kazakh and Russian, counts once, at its best rank).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from qurylys.retrieval.chunking import Corpus
from qurylys.retrieval.embedder import Embedder
from qurylys.retrieval.store import Mode, VectorIndex

KS = (1, 3, 5)
ClauseKey = tuple[str, str]


class EvalQuery(BaseModel):
    id: str
    language: str
    query: str
    relevant: list[dict[str, str]]


def load_queries(path: Path) -> list[EvalQuery]:
    data = json.loads(path.read_text("utf-8"))
    return [EvalQuery(**q) for q in data["queries"]]


def dedupe_ranking(hits: Sequence[tuple[str, str | None]]) -> list[ClauseKey]:
    seen: set[ClauseKey] = set()
    out: list[ClauseKey] = []
    for doc_id, clause_id in hits:
        if clause_id is None:
            continue
        key = (doc_id, clause_id)
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def score_query(ranking: Sequence[ClauseKey], relevant: set[ClauseKey]) -> dict[str, float]:
    """Per-query metrics. Recall@k = |relevant in top k| / |relevant|."""
    out: dict[str, float] = {}
    for k in KS:
        found = len(relevant.intersection(ranking[:k]))
        out[f"hit@{k}"] = 1.0 if found else 0.0
        out[f"recall@{k}"] = found / len(relevant)
    rr = 0.0
    for rank, key in enumerate(ranking[: max(KS)], start=1):
        if key in relevant:
            rr = 1.0 / rank
            break
    out["mrr@5"] = rr
    return out


def aggregate(rows: Sequence[dict[str, float]]) -> dict[str, float]:
    if not rows:
        return {}
    return {m: sum(r[m] for r in rows) / len(rows) for m in rows[0]}


def evaluate(
    queries: Sequence[EvalQuery],
    embedder: Embedder,
    index: VectorIndex,
    *,
    corpus: Corpus = Corpus.NORMS,
    fetch: int = 30,
    mode: Mode | None = None,
) -> dict[str, Any]:
    """Run all queries; returns overall, per-language metrics and per-query ranks."""
    per_query: list[dict[str, Any]] = []
    for q in queries:
        hits = index.search(
            corpus, embedder.embed_query(q.query), limit=fetch, query_text=q.query, mode=mode
        )
        ranking = dedupe_ranking([(h.doc_id, h.clause_id) for h in hits])
        rel = {(r["doc_id"], r["clause_id"]) for r in q.relevant}
        m = score_query(ranking, rel)
        first = next((i for i, k in enumerate(ranking, 1) if k in rel), None)
        per_query.append({"id": q.id, "language": q.language, "first_rel_rank": first, **m})
    result: dict[str, Any] = {
        "n": len(per_query),
        "overall": aggregate(per_query_metrics(per_query)),
    }
    for lang in sorted({p["language"] for p in per_query}):
        sub = [p for p in per_query if p["language"] == lang]
        result[lang] = {"n": len(sub), **aggregate(per_query_metrics(sub))}
    result["per_query"] = per_query
    return result


def per_query_metrics(rows: Sequence[dict[str, Any]]) -> list[dict[str, float]]:
    keys = [f"{m}@{k}" for m in ("hit", "recall") for k in KS] + ["mrr@5"]
    return [{k: r[k] for k in keys} for r in rows]


def main() -> None:
    import argparse

    from qurylys.retrieval.embedder import E5Embedder
    from qurylys.retrieval.store import QdrantIndex

    root = Path(__file__).resolve().parents[4]
    norms = root / "datasets" / "norms"
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", type=Path, nargs="+", default=[norms / "eval_queries.json"])
    ap.add_argument("--url", default="http://localhost:6333")
    ap.add_argument(
        "--modes",
        nargs="+",
        default=["dense", "sparse", "hybrid"],
        choices=["dense", "sparse", "hybrid"],
    )
    ap.add_argument("--full", action="store_true", help="print per-query rows too")
    args = ap.parse_args()
    emb, index = E5Embedder(), QdrantIndex(url=args.url)
    out: dict[str, Any] = {}
    for qpath in args.queries:
        queries = load_queries(qpath)
        for mode in args.modes:
            res = evaluate(queries, emb, index, mode=mode)
            if not args.full:
                res.pop("per_query")
            out[f"{qpath.stem}/{mode}"] = res
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
