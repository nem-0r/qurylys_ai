"""Aggregation, contrasts and inference (ANALYSIS_PLAN §2-§6; RESEARCH_DESIGN §11).

Pipeline per (variant, stratum T):
  §3.1 call-level field score  s_{d,k,r,f}  = mean of unit scores
  §3.2 repetition mean         a_{d,k,f}
  §3.3 excerpt macro           A_{d,k}
  §3.4 condition accuracy      Acc_T(k), Acc_T(k, f)
  §3.5 marginals               ``language_marginal`` / ``terminology_marginal``
  §3.6 / §4 contrasts          Δ_c = mean_d Σ_k w_c(k) A_{d,k}, in percentage points
  §5   paired bootstrap CIs and p_boot, §6 Holm over the primary family, decision labels.

Statistics whose valid-row subsets differ (EXCL_INFRA drops rows per contrast, §5 notes) are
resampled in groups: each distinct subset draws from a fresh
``Generator(PCG64(SeedSequence([seed, stratum_index])))``. For the full-row subset (always
the case under ALL) this is exactly the §5 pseudocode.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from fractions import Fraction

import numpy as np
import numpy.typing as npt

from qurylys.evaluation.bootstrap import (
    ALPHA,
    B_DEFAULT,
    SNAP_DECIMALS,
    bootstrap_means,
    holm_adjust,
    p_boot,
    percentile_ci,
)
from qurylys.evaluation.models import (
    CONDITIONS,
    DOC_TYPES,
    MACRO,
    PRIMARY_FIELDS,
    FieldScoreRow,
)

Array = npt.NDArray[np.float64]

VARIANTS: tuple[str, ...] = ("ALL", "EXCL_INFRA")  # §2

ERROR_CATEGORIES: tuple[str, ...] = (
    "infra_failure",
    "invalid_json",
    "none",
    "missing",
    "wrong_field",
    "hallucinated",
    "incorrect",
)

# --- contrasts (§4) -----------------------------------------------------------------------


@dataclass(frozen=True)
class ContrastSpec:
    id: str
    name: str
    family: str  # primary | secondary | exploratory
    weights: Mapping[str, Fraction]

    @property
    def denominator(self) -> int:
        return math.lcm(*(w.denominator for w in self.weights.values()))

    def numerators(self) -> dict[str, int]:
        d = self.denominator
        return {k: int(w * d) for k, w in self.weights.items()}


def _w(**kw: str) -> dict[str, Fraction]:
    return {k: Fraction(v) for k, v in kw.items()}


_T = Fraction(1, 3)
_H = Fraction(1, 2)
CONTRASTS: tuple[ContrastSpec, ...] = (
    ContrastSpec("C1", "TERM", "primary", {"RU_V": _T, "KZ_V": _T, "MIX_V": _T,
                                           "RU_S": -_T, "KZ_S": -_T, "MIX_S": -_T}),
    ContrastSpec("C2", "KZ-RU", "primary", _w(KZ_S="1", RU_S="-1")),
    ContrastSpec("C3", "MIX-RU", "primary", _w(MIX_S="1", RU_S="-1")),
    ContrastSpec("S1", "TERM_RU", "secondary", _w(RU_V="1", RU_S="-1")),
    ContrastSpec("S2", "TERM_KZ", "secondary", _w(KZ_V="1", KZ_S="-1")),
    ContrastSpec("S3", "TERM_MIX", "secondary", _w(MIX_V="1", MIX_S="-1")),
    ContrastSpec("X1", "INT_KZ", "exploratory", _w(KZ_V="1", KZ_S="-1", RU_V="-1", RU_S="1")),
    ContrastSpec("X2", "INT_MIX", "exploratory", _w(MIX_V="1", MIX_S="-1", RU_V="-1", RU_S="1")),
    ContrastSpec("X3", "LANG_KZ_marg", "exploratory",
                 {"KZ_S": _H, "KZ_V": _H, "RU_S": -_H, "RU_V": -_H}),
    ContrastSpec("X4", "LANG_MIX_marg", "exploratory",
                 {"MIX_S": _H, "MIX_V": _H, "RU_S": -_H, "RU_V": -_H}),
)  # fmt: skip
for _c in CONTRASTS:
    assert sum(_c.weights.values()) == 0, _c.id
PRIMARY_IDS: tuple[str, ...] = tuple(c.id for c in CONTRASTS if c.family == "primary")
# §6: all three primary hypotheses predict a negative Δ (lower accuracy).
EXPECTED_SIGN: Mapping[str, int] = {"C1": -1, "C2": -1, "C3": -1}

# --- result rows (field order == ANALYSIS_PLAN §9 column order) ---------------------------


@dataclass(frozen=True)
class DocConditionRow:
    analysis_variant: str
    doc_type: str
    sample_id: str
    condition: str
    field_name: str
    n_reps_used: int
    accuracy: float | None


@dataclass(frozen=True)
class ConditionAccuracyRow:
    analysis_variant: str
    doc_type: str
    condition: str
    field_name: str
    n_docs: int
    accuracy: float | None
    ci_low: float | None
    ci_high: float | None


@dataclass(frozen=True)
class ContrastRow:
    analysis_variant: str
    doc_type: str
    contrast_id: str
    family: str
    field_name: str
    estimate_pp: float | None
    ci_low_pp: float | None
    ci_high_pp: float | None
    B: int
    bootstrap_seed: int
    p_boot: float | None
    p_holm: float | None
    decision: str
    n_docs: int
    n_neg: int
    n_zero: int
    n_pos: int


@dataclass(frozen=True)
class ErrorCategoryRow:
    doc_type: str
    condition: str
    field_name: str
    error_category: str
    count: int
    proportion: float | None
    denominator: int


@dataclass(frozen=True)
class AnalysisResult:
    doc_condition: tuple[DocConditionRow, ...]
    condition_accuracy: tuple[ConditionAccuracyRow, ...]
    contrasts: tuple[ContrastRow, ...]


# --- §3: tables -----------------------------------------------------------------------------


@dataclass(frozen=True)
class StratumTable:
    doc_type: str
    variant: str
    fields: tuple[str, ...]
    sample_ids: tuple[str, ...]  # sorted
    M: Array  # (n, |K|)  A_{d,k}; NaN = no data (EXCL_INFRA only)
    Mf: Array  # (n, |K|, |F|)  a_{d,k,f}
    n_reps: npt.NDArray[np.int64]  # (n, |K|)


def build_stratum_table(
    rows: Sequence[FieldScoreRow],
    doc_type: str,
    variant: str,
    fields: Sequence[str] | None = None,
) -> StratumTable:
    """§3 steps 1-3 for one stratum and variant (§2)."""
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}")
    fs = tuple(fields if fields is not None else PRIMARY_FIELDS[doc_type])
    fidx = {f: i for i, f in enumerate(fs)}
    units: dict[tuple[str, str, int], dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    infra: set[tuple[str, str, int]] = set()
    docs: set[str] = set()
    for r in rows:
        if r.doc_type != doc_type:
            continue
        call = (r.sample_id, r.condition, r.repetition)
        docs.add(r.sample_id)
        if r.error_category == "infra_failure":
            infra.add(call)
        if r.field_name in fidx:
            units[call][r.field_name].append(1 if r.is_correct else 0)
    sample_ids = tuple(sorted(docs))
    n, nk, nf = len(sample_ids), len(CONDITIONS), len(fs)
    M = np.full((n, nk), np.nan)
    Mf = np.full((n, nk, nf), np.nan)
    n_reps = np.zeros((n, nk), dtype=np.int64)
    by_cell: dict[tuple[str, str], list[int]] = defaultdict(list)
    for call in units:
        if variant == "EXCL_INFRA" and call in infra:
            continue
        by_cell[(call[0], call[1])].append(call[2])
    for di, sid in enumerate(sample_ids):
        for ki, cond in enumerate(CONDITIONS):
            reps = sorted(by_cell.get((sid, cond), []))
            if not reps:
                if variant == "ALL":
                    raise ValueError(f"ALL variant: no calls for ({sid}, {cond}); run incomplete")
                continue
            a = [0.0] * nf
            for rep in reps:
                for f, i in fidx.items():
                    s = units[(sid, cond, rep)][f]
                    if not s:
                        raise ValueError(f"no units for field {f} in call {(sid, cond, rep)}")
                    a[i] += sum(s) / len(s)  # §3.1
            a = [x / len(reps) for x in a]  # §3.2
            Mf[di, ki, :] = a
            M[di, ki] = sum(a) / nf  # §3.3
            n_reps[di, ki] = len(reps)
    return StratumTable(doc_type, variant, fs, sample_ids, M, Mf, n_reps)


def language_marginal(table: StratumTable, language: str) -> float:
    """§3.5 ``Acc_T(L) = mean_d mean_{t in S,V} A_{d,L_t}`` (language: RU | KZ | MIX)."""
    cols = [CONDITIONS.index(f"{language}_S"), CONDITIONS.index(f"{language}_V")]
    return float(np.mean(np.mean(table.M[:, cols], axis=1)))


def terminology_marginal(table: StratumTable, terminology: str) -> float:
    """§3.5 ``Acc_T(t) = mean_d mean_L A_{d,L_t}`` (terminology: S | V)."""
    cols = [CONDITIONS.index(f"{lang}_{terminology}") for lang in ("RU", "KZ", "MIX")]
    return float(np.mean(np.mean(table.M[:, cols], axis=1)))


# --- §3.4 / §3.6 statistics + §5 bootstrap -------------------------------------------------


@dataclass
class _Stat:
    kind: str  # "acc" | "contrast"
    key: str
    field: str
    values: Array  # (n,) NaN outside ``valid``
    valid: tuple[int, ...]


def _collect_stats(table: StratumTable) -> list[_Stat]:
    stats: list[_Stat] = []
    n = len(table.sample_ids)
    layers: list[tuple[str, Array]] = [(MACRO, table.M)]
    layers += [(f, table.Mf[:, :, i]) for i, f in enumerate(table.fields)]
    for field, mat in layers:
        for ki, cond in enumerate(CONDITIONS):
            col = mat[:, ki]
            valid = tuple(int(i) for i in np.flatnonzero(~np.isnan(col)))
            stats.append(_Stat("acc", cond, field, col.copy(), valid))
        for c in CONTRASTS:
            numer = c.numerators()
            ks = [CONDITIONS.index(k) for k in numer]
            w = np.array([float(numer[CONDITIONS[k]]) for k in ks])
            sub = mat[:, ks]
            ok = ~np.isnan(sub).any(axis=1)
            vals = np.full(n, np.nan)
            vals[ok] = (sub[ok] @ w) / c.denominator
            stats.append(
                _Stat("contrast", c.id, field, vals, tuple(int(i) for i in np.flatnonzero(ok)))
            )
    return stats


def _bootstrap_stats(
    stats: list[_Stat], seed: int, stratum_index: int, b: int
) -> list[Array | None]:
    groups: dict[tuple[int, ...], list[int]] = {}
    for i, s in enumerate(stats):
        if s.valid:
            groups.setdefault(s.valid, []).append(i)
    out: list[Array | None] = [None] * len(stats)
    for valid, members in groups.items():
        cols = np.column_stack([stats[i].values[list(valid)] for i in members])
        boot = bootstrap_means(cols, seed, stratum_index, b)
        for j, i in enumerate(members):
            out[i] = boot[:, j]
    return out


def analyze(
    rows: Sequence[FieldScoreRow],
    bootstrap_seed: int,
    b: int = B_DEFAULT,
    fields: Mapping[str, Sequence[str]] | None = None,
    variants: Sequence[str] = VARIANTS,
) -> AnalysisResult:
    """Full ANALYSIS_PLAN §3-§6 computation for every stratum present in ``rows``."""
    doc_cond: list[DocConditionRow] = []
    cond_acc: list[ConditionAccuracyRow] = []
    contrasts: list[ContrastRow] = []
    present = [t for t in DOC_TYPES if any(r.doc_type == t for r in rows)]

    for variant in variants:
        primary: list[tuple[int, float]] = []  # (row position in ``contrasts``, p_boot)
        for doc_type in present:
            stratum_index = DOC_TYPES.index(doc_type)
            f_t = None if fields is None else fields[doc_type]
            table = build_stratum_table(rows, doc_type, variant, f_t)
            for di, sid in enumerate(table.sample_ids):
                for ki, cond in enumerate(CONDITIONS):
                    nrep = int(table.n_reps[di, ki])
                    vals = [(MACRO, table.M[di, ki])] + [
                        (f, table.Mf[di, ki, i]) for i, f in enumerate(table.fields)
                    ]
                    for f, v in vals:
                        acc = None if np.isnan(v) else float(v)
                        doc_cond.append(DocConditionRow(variant, doc_type, sid, cond, f, nrep, acc))

            stats = _collect_stats(table)
            boots = _bootstrap_stats(stats, bootstrap_seed, stratum_index, b)
            for s, boot in zip(stats, boots, strict=True):
                if s.kind == "acc":
                    if boot is None:
                        cond_acc.append(
                            ConditionAccuracyRow(
                                variant, doc_type, s.key, s.field, 0, None, None, None
                            )
                        )
                        continue
                    est = float(np.mean(s.values[list(s.valid)]))
                    lo, hi = percentile_ci(boot, est)
                    cond_acc.append(
                        ConditionAccuracyRow(
                            variant, doc_type, s.key, s.field, len(s.valid), est, lo, hi
                        )
                    )
                    continue
                spec = next(c for c in CONTRASTS if c.id == s.key)
                family = spec.family
                if family == "primary" and s.field != MACRO:
                    family = "secondary"  # §2 (design): per-field versions are secondary
                if boot is None:
                    contrasts.append(
                        ContrastRow(variant, doc_type, s.key, family, s.field, None, None, None,
                                    b, bootstrap_seed, None, None, "", 0, 0, 0, 0)
                    )  # fmt: skip
                    continue
                d = s.values[list(s.valid)]
                est_pp = float(np.mean(d)) * 100.0
                lo, hi = percentile_ci(boot * 100.0, est_pp)
                snapped = np.round(d, SNAP_DECIMALS)
                row = ContrastRow(
                    variant, doc_type, s.key, family, s.field,
                    est_pp, lo, hi, b, bootstrap_seed, p_boot(boot), None, "",
                    len(d), int(np.sum(snapped < 0)), int(np.sum(snapped == 0)),
                    int(np.sum(snapped > 0)),
                )  # fmt: skip
                if family == "primary":
                    primary.append((len(contrasts), row.p_boot or 0.0))
                contrasts.append(row)

        # §6: Holm over the primary family (3 contrasts x strata present) within the variant.
        adj = holm_adjust([p for _, p in primary])
        for (pos, _), p_adj in zip(primary, adj, strict=True):
            r = contrasts[pos]
            est = r.estimate_pp or 0.0
            if p_adj < ALPHA:
                decision = (
                    "supported" if np.sign(est) == EXPECTED_SIGN[r.contrast_id] else "contradicted"
                )
            else:
                decision = "not_supported"
            contrasts[pos] = replace(r, p_holm=p_adj, decision=decision)

    return AnalysisResult(tuple(doc_cond), tuple(cond_acc), tuple(contrasts))


# --- §7: error categories ---------------------------------------------------------------


def error_category_table(rows: Sequence[FieldScoreRow]) -> tuple[ErrorCategoryRow, ...]:
    """Counts/proportions of all 7 categories (zeros shown) per doc_type x condition x field.

    Rows are emitted for every field present plus ``__all__`` (all scored units, so counts
    sum to the planned total including exploratory ``description`` units).
    """
    counts: dict[tuple[str, str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in rows:
        for fname in (r.field_name, "__all__"):
            counts[(r.doc_type, r.condition, fname)][r.error_category] += 1
    out: list[ErrorCategoryRow] = []
    order = {c: i for i, c in enumerate(CONDITIONS)}
    for dt, cond, fname in sorted(
        counts, key=lambda k: (DOC_TYPES.index(k[0]), order[k[1]], k[2] != "__all__", k[2])
    ):
        c = counts[(dt, cond, fname)]
        total = sum(c.values())
        for cat in ERROR_CATEGORIES:
            out.append(
                ErrorCategoryRow(dt, cond, fname, cat, c.get(cat, 0), c.get(cat, 0) / total, total)
            )
    return tuple(out)
