"""Reciprocal Rank Fusion (Cormack, Clarke & Buettcher, SIGIR 2009).

    rrf(d) = sum_r  w_r / (k + rank_r(d))        rank is 1-based, k = 60

k=60 is the constant from the original paper and the de-facto default (Elastic, Azure AI Search,
OpenSearch). It is *not* tuned here. It is done client-side because Qdrant v1.15 server-side RRF
has a fixed, non-configurable k (a ``k`` parameter exists in client 1.20 but only newer servers
honour it), and because client-side fusion lets us evaluate dense-only/sparse-only/hybrid from
the same code path. Per-ranker weights default to 1.0 (no weighting).
"""

from __future__ import annotations

from collections.abc import Hashable, Sequence

RRF_K = 60


def rrf_fuse[T: Hashable](
    rankings: Sequence[Sequence[T]],
    *,
    k: int = RRF_K,
    weights: Sequence[float] | None = None,
) -> list[tuple[T, float]]:
    """Fuse best-first rankings; ties broken by best (lowest) rank, then first-seen order."""
    if weights is not None and len(weights) != len(rankings):
        raise ValueError("weights must match rankings")
    scores: dict[T, float] = {}
    best: dict[T, int] = {}
    order: dict[T, int] = {}
    for ri, ranking in enumerate(rankings):
        w = 1.0 if weights is None else weights[ri]
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + w / (k + rank)
            best[item] = min(best.get(item, rank), rank)
            order.setdefault(item, len(order))
    ranked = sorted(scores, key=lambda x: (-scores[x], best[x], order[x]))
    return [(x, scores[x]) for x in ranked]
