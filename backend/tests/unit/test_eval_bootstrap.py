"""Bootstrap, percentile CI, p_boot and Holm (ANALYSIS_PLAN §5, §6). Synthetic numbers."""

import numpy as np

from qurylys.evaluation.bootstrap import (
    bootstrap_means,
    draw_indices,
    holm_adjust,
    make_rng,
    p_boot,
    percentile_ci,
)


def test_matches_spec_pseudocode_exactly() -> None:
    vals = np.arange(15, dtype=float).reshape(15, 1) / 14.0
    got = bootstrap_means(vals, 12345, 1, 50)
    rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence([12345, 1])))
    for b in range(50):
        idx = rng.integers(0, 15, size=15)
        assert got[b, 0] == vals[idx, 0].mean()


def test_same_seed_identical_bytes_different_seed_or_stratum_differs() -> None:
    v = np.random.default_rng(0).random((15, 4))
    a = bootstrap_means(v, 7, 0, 200)
    b = bootstrap_means(v, 7, 0, 200)
    assert a.tobytes() == b.tobytes()
    assert a.tobytes() != bootstrap_means(v, 8, 0, 200).tobytes()
    assert a.tobytes() != bootstrap_means(v, 7, 1, 200).tobytes()


def test_large_seed_accepted() -> None:
    seed = int("f" * 15, 16)
    assert draw_indices(make_rng(seed, 0), 15, 3).shape == (3, 15)


def test_percentile_ci_hand_example() -> None:
    x = np.arange(101, dtype=float)  # 0..100: linear quantiles at positions 2.5 and 97.5
    assert percentile_ci(x, 50.0) == (2.5, 97.5)


def test_degenerate_ci_is_point() -> None:
    assert percentile_ci(np.full(2000, 0.3), 0.3) == (0.3, 0.3)
    v = np.full((15, 1), 0.25)
    boot = bootstrap_means(v, 1, 0, 100)
    assert percentile_ci(boot[:, 0], 0.25) == (0.25, 0.25)


def test_p_boot_hand_examples() -> None:
    # B=9; le = #(<=0), ge = #(>=0)
    assert p_boot(np.array([-1, -1, 0, 0, 1, 1, 1, 1, 1.0])) == 1.0  # min(5/10, 8/10)*2 = 1.0
    assert abs(p_boot(np.ones(9)) - 0.2) < 1e-15  # le=0 -> 1/10 ; ge=9 -> 10/10 ; 2*0.1
    assert abs(p_boot(-np.ones(9)) - 0.2) < 1e-15
    assert p_boot(np.zeros(9)) == 1.0
    # B=2000 all on one side: 2/2001
    assert abs(p_boot(np.full(2000, -5.0)) - 2 / 2001) < 1e-15


def test_p_boot_ignores_float_noise_around_zero() -> None:
    assert p_boot(np.full(9, 1e-17)) == 1.0


def test_holm_hand_example() -> None:
    # m=4. sorted: .005*4=.02, .01*3=.03, .03*2=.06, .04*1=.04 -> running max .06
    adj = holm_adjust([0.01, 0.04, 0.03, 0.005])
    assert np.allclose(adj, [0.03, 0.06, 0.06, 0.02])


def test_holm_caps_at_one_and_keeps_input_order() -> None:
    assert holm_adjust([0.6, 0.5]) == [1.0, 1.0]
    assert holm_adjust([]) == []
    assert holm_adjust([0.02]) == [0.02]
    adj = holm_adjust([0.001, 0.2, 0.012, 0.012, 0.9, 0.04])
    # sorted: .001*6=.006, .012*5=.06, .012*4=.048->.06, .04*3=.12, .2*2=.4, .9*1=.9
    assert np.allclose(adj, [0.006, 0.4, 0.06, 0.06, 0.9, 0.12])


def test_pairing_makes_contrast_ci_narrower_than_independent_resampling() -> None:
    rng = np.random.default_rng(42)
    base = np.linspace(0.2, 0.9, 15)  # large between-excerpt spread
    a = base
    b = base - 0.05 + rng.normal(0, 0.005, 15)  # constant true effect + tiny noise
    both = np.column_stack([a, b, b - a])
    boot = bootstrap_means(both, 99, 0, 2000)
    lo, hi = percentile_ci(boot[:, 2], float(np.mean(b - a)))
    # independent resampling of the two conditions (pairing destroyed)
    g = np.random.Generator(np.random.PCG64(np.random.SeedSequence([99, 0])))
    ia = np.stack([g.integers(0, 15, 15) for _ in range(2000)])
    ib = np.stack([g.integers(0, 15, 15) for _ in range(2000)])
    ind = b[ib].mean(axis=1) - a[ia].mean(axis=1)
    ilo, ihi = percentile_ci(ind, float(np.mean(b - a)))
    assert (hi - lo) < 0.2 * (ihi - ilo)
    # pairing within a replicate: the contrast replicate equals diff of the condition replicates
    assert np.allclose(boot[:, 2], boot[:, 1] - boot[:, 0])
