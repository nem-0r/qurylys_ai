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
    CONDITION_SPECIFIC_FIELDS,
    CONDITIONS,
    DOC_TYPES,
    MACRO,
    PRIMARY_FIELDS,
    FieldScoreRow,
)

Array = npt.NDArray[np.float64]

# 2.0.0 (D32, aligned to A6, 2026-11-06): primary family = per-language terminology effects
# S1-S3 x {contract, boq}; C1-C3 secondary; BoQ `description` in the primary macro; BoQ
# 5-field sensitivity macro emitted as extra analysis variants (SENSITIVITY_VARIANTS).
ANALYSIS_VERSION = "2.0.0"

VARIANTS: tuple[str, ...] = ("ALL", "EXCL_INFRA")  # §2
SENSITIVITY_SUFFIX = "_BOQ5"  # ANALYSIS_PLAN §7: BoQ macro without `description`
SENSITIVITY_VARIANTS: tuple[str, ...] = tuple(v + SENSITIVITY_SUFFIX for v in VARIANTS)
SENSITIVITY_FAMILY = "sensitivity"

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
    ContrastSpec("S1", "TERM_RU", "primary", _w(RU_V="1", RU_S="-1")),
    ContrastSpec("S2", "TERM_KZ", "primary", _w(KZ_V="1", KZ_S="-1")),
    ContrastSpec("S3", "TERM_MIX", "primary", _w(MIX_V="1", MIX_S="-1")),
    ContrastSpec("C1", "TERM", "secondary", {"RU_V": _T, "KZ_V": _T, "MIX_V": _T,
                                             "RU_S": -_T, "KZ_S": -_T, "MIX_S": -_T}),
    ContrastSpec("C2", "KZ-RU", "secondary", _w(KZ_S="1", RU_S="-1")),
    ContrastSpec("C3", "MIX-RU", "secondary", _w(MIX_S="1", RU_S="-1")),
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
# §6: H1 predicts a negative Δ (VARIANT lower than STANDARD) within each language.
EXPECTED_SIGN: Mapping[str, int] = {"S1": -1, "S2": -1, "S3": -1}
PILOT_DECISION = "pilot_not_confirmatory"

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


ExpectedUnits = Mapping[tuple[str, str], Mapping[str, int]]
"""(doc_type, sample_id) -> {field: number of non-excluded gold units} (from the gold set)."""


def build_stratum_table(
    rows: Sequence[FieldScoreRow],
    doc_type: str,
    variant: str,
    fields: Sequence[str] | None = None,
    *,
    expected_units: ExpectedUnits | None = None,
    repetitions: int | None = None,
) -> StratumTable:
    """§3 steps 1-3 for one stratum and variant (§2).

    Coverage is validated before anything is averaged (no silent denominators):
    - every (excerpt, condition, planned repetition) must have scored rows, in both variants
      (EXCL_INFRA drops infra calls *after* this check). ``repetitions`` = planned count;
      without it the repetition set seen in the stratum is required for every cell.
    - every call of an excerpt must carry the same number of units per field, equal to
      ``expected_units`` when given.
    Zero-eligible-unit policy (§1 "excluded units are removed for all conditions"): a field
    with no eligible gold unit in an excerpt (all its units excluded before freeze) is left
    out of that excerpt's macro for all six conditions (mean over its eligible fields), and
    that excerpt does not enter the per-field statistics of the field (NaN in ``Mf``).
    """
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}")
    fs = tuple(fields if fields is not None else PRIMARY_FIELDS[doc_type])
    fidx = {f: i for i, f in enumerate(fs)}
    units: dict[tuple[str, str, int], dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    infra: set[tuple[str, str, int]] = set()
    calls: set[tuple[str, str, int]] = set()
    docs: set[str] = set()
    for r in rows:
        if r.doc_type != doc_type:
            continue
        call = (r.sample_id, r.condition, r.repetition)
        docs.add(r.sample_id)
        calls.add(call)
        if r.error_category == "infra_failure":
            infra.add(call)
        if r.field_name in fidx:
            units[call][r.field_name].append(1 if r.is_correct else 0)
    if expected_units is not None:
        want_docs = {sid for (dt, sid) in expected_units if dt == doc_type}
        if want_docs - docs:
            raise ValueError(f"run incomplete: no scored calls for {sorted(want_docs - docs)}")
        docs |= want_docs
    reps_planned = set(range(repetitions)) if repetitions is not None else {c[2] for c in calls}
    for sid in sorted(docs):
        for cond in CONDITIONS:
            for rep in sorted(reps_planned):
                if (sid, cond, rep) not in calls:
                    raise ValueError(
                        f"{variant} variant: run incomplete: repetition {rep} of ({sid}, {cond}) "
                        "has no scored units"
                    )
    extra = sorted({c for c in calls if c[2] not in reps_planned})
    if extra:
        raise ValueError(f"unplanned repetitions present: {extra[:3]}")

    sample_ids = tuple(sorted(docs))
    eligible: dict[str, tuple[bool, ...]] = {}
    for sid in sample_ids:
        flags = []
        for f in fs:
            seen = {len(units[(sid, k, r)][f]) for k in CONDITIONS for r in reps_planned}
            if expected_units is not None:
                want = int(expected_units.get((doc_type, sid), {}).get(f, 0))
                if seen != {want}:
                    raise ValueError(
                        f"field {f} of {sid}: expected {want} units per call, found {sorted(seen)}"
                    )
            elif len(seen) != 1:
                raise ValueError(
                    f"field {f} of {sid}: inconsistent number of units per call {sorted(seen)}"
                )
            flags.append(seen.pop() > 0)
        if not any(flags):
            raise ValueError(f"excerpt {sid} has no eligible units in any primary field")
        eligible[sid] = tuple(flags)

    n, nk, nf = len(sample_ids), len(CONDITIONS), len(fs)
    M = np.full((n, nk), np.nan)
    Mf = np.full((n, nk, nf), np.nan)
    n_reps = np.zeros((n, nk), dtype=np.int64)
    for di, sid in enumerate(sample_ids):
        ok = eligible[sid]
        for ki, cond in enumerate(CONDITIONS):
            reps = sorted(
                r for r in reps_planned if not (variant == "EXCL_INFRA" and (sid, cond, r) in infra)
            )
            if not reps:
                continue  # EXCL_INFRA: all repetitions infra -> d dropped for k (§2)
            a = [0.0] * nf
            for rep in reps:
                for f, i in fidx.items():
                    if ok[i]:
                        s = units[(sid, cond, rep)][f]
                        a[i] += sum(s) / len(s)  # §3.1
            vals = [x / len(reps) if ok[i] else math.nan for i, x in enumerate(a)]  # §3.2
            Mf[di, ki, :] = vals
            used = [v for i, v in enumerate(vals) if ok[i]]
            M[di, ki] = sum(used) / len(used)  # §3.3 over eligible fields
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


def _collect_stats(table: StratumTable, macro_only: bool = False) -> list[_Stat]:
    stats: list[_Stat] = []
    n = len(table.sample_ids)
    layers: list[tuple[str, Array]] = [(MACRO, table.M)]
    if not macro_only:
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
    *,
    expected_units: ExpectedUnits | None = None,
    repetitions: int | None = None,
    confirmatory: bool = True,
) -> AnalysisResult:
    """Full ANALYSIS_PLAN §3-§6 computation for every stratum present in ``rows``."""
    doc_cond: list[DocConditionRow] = []
    cond_acc: list[ConditionAccuracyRow] = []
    contrasts: list[ContrastRow] = []
    present = [t for t in DOC_TYPES if any(r.doc_type == t for r in rows)]

    def emit(
        table: StratumTable, label: str, doc_type: str, stratum_index: int, sensitivity: bool
    ) -> list[tuple[int, float]]:
        """Append rows of one table under ``label``; returns primary (position, p_boot)."""
        primary: list[tuple[int, float]] = []
        for di, sid in enumerate(table.sample_ids):
            for ki, cond in enumerate(CONDITIONS):
                nrep = int(table.n_reps[di, ki])
                vals = [(MACRO, table.M[di, ki])]
                if not sensitivity:
                    vals += [(f, table.Mf[di, ki, i]) for i, f in enumerate(table.fields)]
                for f, v in vals:
                    acc = None if np.isnan(v) else float(v)
                    doc_cond.append(DocConditionRow(label, doc_type, sid, cond, f, nrep, acc))

        stats = _collect_stats(table, macro_only=sensitivity)
        boots = _bootstrap_stats(stats, bootstrap_seed, stratum_index, b)
        for s, boot in zip(stats, boots, strict=True):
            if s.kind == "acc":
                if boot is None:
                    cond_acc.append(
                        ConditionAccuracyRow(label, doc_type, s.key, s.field, 0, None, None, None)
                    )
                    continue
                est = float(np.mean(s.values[list(s.valid)]))
                lo, hi = percentile_ci(boot, est)
                cond_acc.append(
                    ConditionAccuracyRow(label, doc_type, s.key, s.field, len(s.valid), est, lo, hi)
                )
                continue
            spec = next(c for c in CONTRASTS if c.id == s.key)
            family = spec.family
            if sensitivity:
                family = SENSITIVITY_FAMILY  # never part of the Holm family, no decision
            elif family == "primary" and s.field != MACRO:
                family = "secondary"  # §2 (design): per-field versions are secondary
            if boot is None:
                contrasts.append(
                    ContrastRow(label, doc_type, s.key, family, s.field, None, None, None,
                                b, bootstrap_seed, None, None, "", 0, 0, 0, 0)
                )  # fmt: skip
                continue
            d = s.values[list(s.valid)]
            est_pp = float(np.mean(d)) * 100.0
            lo, hi = percentile_ci(boot * 100.0, est_pp)
            snapped = np.round(d, SNAP_DECIMALS)
            row = ContrastRow(
                label, doc_type, s.key, family, s.field,
                est_pp, lo, hi, b, bootstrap_seed, p_boot(boot), None, "",
                len(d), int(np.sum(snapped < 0)), int(np.sum(snapped == 0)),
                int(np.sum(snapped > 0)),
            )  # fmt: skip
            if family == "primary":
                primary.append((len(contrasts), row.p_boot or 0.0))
            contrasts.append(row)
        return primary

    for variant in variants:
        primary: list[tuple[int, float]] = []  # (row position in ``contrasts``, p_boot)
        sensitivity_tables: list[tuple[StratumTable, str, int]] = []
        for doc_type in present:
            stratum_index = DOC_TYPES.index(doc_type)
            f_t = None if fields is None else fields[doc_type]
            table = build_stratum_table(
                rows, doc_type, variant, f_t, expected_units=expected_units, repetitions=repetitions
            )
            primary += emit(table, variant, doc_type, stratum_index, False)
            if doc_type == "boq" and "description" in table.fields:
                # §7 sensitivity: same excerpts, same resampling stream (seed, stratum), macro
                # over the BoQ fields without the condition-specific `description`.
                sens_fields = tuple(f for f in table.fields if f not in CONDITION_SPECIFIC_FIELDS)
                sens = build_stratum_table(
                    rows, doc_type, variant, sens_fields,
                    expected_units=expected_units, repetitions=repetitions,
                )  # fmt: skip
                sensitivity_tables.append((sens, variant + SENSITIVITY_SUFFIX, stratum_index))

        # §6: Holm over the primary family (3 contrasts x strata present) within the variant.
        adj = holm_adjust([p for _, p in primary])
        for (pos, _), p_adj in zip(primary, adj, strict=True):
            r = contrasts[pos]
            est = r.estimate_pp or 0.0
            if not confirmatory:
                decision = PILOT_DECISION  # pilot: never a confirmatory decision (§1)
            elif p_adj < ALPHA:
                decision = (
                    "supported" if np.sign(est) == EXPECTED_SIGN[r.contrast_id] else "contradicted"
                )
            else:
                decision = "not_supported"
            contrasts[pos] = replace(r, p_holm=p_adj, decision=decision)
        for sens, label, stratum_index in sensitivity_tables:
            emit(sens, label, "boq", stratum_index, True)

    return AnalysisResult(tuple(doc_cond), tuple(cond_acc), tuple(contrasts))


# --- §7: error categories ---------------------------------------------------------------


def error_category_table(rows: Sequence[FieldScoreRow]) -> tuple[ErrorCategoryRow, ...]:
    """Counts/proportions of all 7 categories (zeros shown) per doc_type x condition x field.

    Rows are emitted for every field present plus ``__all__`` (all scored units, so counts
    sum to the planned total including the condition-specific ``description`` units).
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
