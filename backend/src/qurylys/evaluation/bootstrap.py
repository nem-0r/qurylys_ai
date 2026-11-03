"""Paired document-level stratified bootstrap and Holm-Bonferroni (ANALYSIS_PLAN §5, §6)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import numpy.typing as npt

Array = npt.NDArray[np.float64]

B_DEFAULT = 2000  # ANALYSIS_PLAN §5
ALPHA = 0.05
SNAP_DECIMALS = 12  # float-noise guard for sign counts / p_boot comparisons with 0


def make_rng(bootstrap_seed: int, stratum_index: int) -> np.random.Generator:
    """``Generator(PCG64(SeedSequence([bootstrap_seed, stratum_index])))`` (§5)."""
    return np.random.Generator(
        np.random.PCG64(np.random.SeedSequence([bootstrap_seed, stratum_index]))
    )


def draw_indices(rng: np.random.Generator, n: int, b: int) -> npt.NDArray[np.int64]:
    """B replicate index vectors; replicate b is ``rng.integers(0, n, size=n)`` (§5)."""
    if n < 1:
        raise ValueError("cannot bootstrap an empty stratum")
    return np.stack([rng.integers(0, n, size=n) for _ in range(b)]).astype(np.int64)


def bootstrap_means(
    values: Array, bootstrap_seed: int, stratum_index: int, b: int = B_DEFAULT
) -> Array:
    """Bootstrap replicates of column means.

    ``values`` is ``(n_docs, n_stats)``; every statistic (conditions, contrasts, fields) in
    a replicate uses the *same* resampled excerpt rows, so pairing is preserved (§5).
    Returns ``(B, n_stats)``.
    """
    v = np.asarray(values, dtype=np.float64)
    if v.ndim != 2:
        raise ValueError("values must be 2-D (n_docs, n_stats)")
    idx = draw_indices(make_rng(bootstrap_seed, stratum_index), v.shape[0], b)
    return np.asarray(v[idx].mean(axis=1), dtype=np.float64)


def percentile_ci(boot: Array, estimate: float, alpha: float = ALPHA) -> tuple[float, float]:
    """95 % percentile CI, ``numpy.quantile(..., method="linear")``; degenerate -> [θ, θ] (§5)."""
    x = np.asarray(boot, dtype=np.float64)
    if x.size == 0 or bool(np.all(x == x[0])):
        return estimate, estimate
    lo, hi = np.quantile(x, [alpha / 2, 1 - alpha / 2], method="linear")
    return float(lo), float(hi)


def p_boot(boot_deltas: Array) -> float:
    """``min(1, 2·min((1+#{Δ*≤0})/(B+1), (1+#{Δ*≥0})/(B+1)))`` (§5)."""
    d = np.round(np.asarray(boot_deltas, dtype=np.float64), SNAP_DECIMALS)
    b = d.size
    le = int(np.sum(d <= 0))
    ge = int(np.sum(d >= 0))
    return float(min(1.0, 2.0 * min((1 + le) / (b + 1), (1 + ge) / (b + 1))))


def holm_adjust(pvals: Sequence[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values (§6), returned in input order.

    Sort ascending (stable); ``adj_(i) = max_{j<=i} min(1, (m - j + 1) · p_(j))``.
    """
    m = len(pvals)
    order = sorted(range(m), key=lambda i: (pvals[i], i))
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvals[i]))
        adj[i] = running
    return adj
