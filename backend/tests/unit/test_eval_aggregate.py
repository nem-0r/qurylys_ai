"""Aggregation on a tiny hand-computed dataset (ANALYSIS_PLAN §3, §4, §2, §6).

Everything here is synthetic. Fields are overridden to ("a", "b") so numbers stay small:
field a has one unit per call; field b has two units (gold lines) per call.

Dataset (2 excerpts d1, d2; 2 repetitions r0, r1; conditions in order
RU_S, RU_V, KZ_S, KZ_V, MIX_S, MIX_V). Unless listed, every unit is correct (accuracy 1).
  d1 RU_S: r0 a=1 b=[1,0]; r1 a=0 b=[1,1]
           s_a = 1, 0 -> a_a = 0.5; s_b = 0.5, 1 -> a_b = 0.75; A = 0.625
  d1 KZ_S: all units wrong in both reps -> A = 0
  d2 RU_V: all units wrong -> A = 0
  d2 KZ_S: a=1, b=[1,0] both reps -> a_a = 1, a_b = 0.5 -> A = 0.75
Excerpt macro matrix A (rows d1, d2):
  d1 = [0.625, 1, 0,    1, 1, 1]
  d2 = [1,     0, 0.75, 1, 1, 1]
"""

import dataclasses

import pytest

from qurylys.evaluation.aggregate import (
    CONTRASTS,
    EXPECTED_SIGN,
    PRIMARY_IDS,
    analyze,
    build_stratum_table,
    error_category_table,
    language_marginal,
    terminology_marginal,
)
from qurylys.evaluation.models import CONDITIONS, MACRO, FieldScoreRow

FIELDS = {"contract": ("a", "b")}
NB = {"a": 1, "b": 2}


def _rows(
    doc: str,
    cond: str,
    rep: int,
    a: list[int],
    b: list[int],
    cat: str | None = None,
    doc_type: str = "contract",
) -> list[FieldScoreRow]:
    out = []
    for fname, vals in (("a", a), ("b", b)):
        for i, v in enumerate(vals):
            c = cat or ("none" if v else "incorrect")
            out.append(
                FieldScoreRow(
                    f"{doc}-{cond}-{rep}",
                    doc,
                    doc_type,
                    cond,
                    "RU",
                    "STANDARD",
                    rep,
                    fname,
                    f"L{i}",
                    "n/a",
                    "x",
                    False,
                    "x",
                    "x",
                    True,
                    bool(v),
                    c,
                    "1.0.0",
                )
            )
    return out


def _dataset(infra_d1_ru_s_r1: bool = False) -> list[FieldScoreRow]:
    rows: list[FieldScoreRow] = []
    special = {
        ("d1", "RU_S", 0): ([1], [1, 0]),
        ("d1", "RU_S", 1): ([0], [1, 1]),
        ("d1", "KZ_S", 0): ([0], [0, 0]),
        ("d1", "KZ_S", 1): ([0], [0, 0]),
        ("d2", "RU_V", 0): ([0], [0, 0]),
        ("d2", "RU_V", 1): ([0], [0, 0]),
        ("d2", "KZ_S", 0): ([1], [1, 0]),
        ("d2", "KZ_S", 1): ([1], [1, 0]),
    }
    for d in ("d1", "d2"):
        for k in CONDITIONS:
            for r in (0, 1):
                a, b = special.get((d, k, r), ([1], [1, 1]))
                cat = None
                if infra_d1_ru_s_r1 and (d, k, r) == ("d1", "RU_S", 1):
                    a, b, cat = [0], [0, 0], "infra_failure"
                rows += _rows(d, k, r, a, b, cat)
    return rows


def _c(res, variant, cid, field=MACRO, doc_type="contract"):  # type: ignore[no-untyped-def]
    (row,) = [
        r
        for r in res.contrasts
        if (r.analysis_variant, r.doc_type, r.contrast_id, r.field_name)
        == (variant, doc_type, cid, field)
    ]
    return row


def _acc(res, variant, cond, field=MACRO):  # type: ignore[no-untyped-def]
    (row,) = [
        r
        for r in res.condition_accuracy
        if (r.analysis_variant, r.condition, r.field_name) == (variant, cond, field)
    ]
    return row


def test_excerpt_macro_matrix_by_hand() -> None:
    t = build_stratum_table(_dataset(), "contract", "ALL", ("a", "b"))
    assert t.sample_ids == ("d1", "d2")
    assert t.M.tolist() == [[0.625, 1, 0, 1, 1, 1], [1, 0, 0.75, 1, 1, 1]]
    assert t.Mf[0, 0].tolist() == [0.5, 0.75]  # d1 RU_S (a_a, a_b)
    assert t.n_reps.min() == 2


def test_condition_accuracy_and_field_accuracy() -> None:
    res = analyze(_dataset(), bootstrap_seed=1, b=200, fields=FIELDS, variants=("ALL",))
    # (0.625 + 1)/2 ; (1 + 0)/2 ; (0 + 0.75)/2 ; others 1
    assert _acc(res, "ALL", "RU_S").accuracy == pytest.approx(0.8125)
    assert _acc(res, "ALL", "RU_V").accuracy == pytest.approx(0.5)
    assert _acc(res, "ALL", "KZ_S").accuracy == pytest.approx(0.375)
    assert _acc(res, "ALL", "KZ_V").accuracy == 1.0
    # per field RU_S: a: (0.5 + 1)/2 = 0.75 ; b: (0.75 + 1)/2 = 0.875
    assert _acc(res, "ALL", "RU_S", "a").accuracy == pytest.approx(0.75)
    assert _acc(res, "ALL", "RU_S", "b").accuracy == pytest.approx(0.875)
    assert _acc(res, "ALL", "RU_S").n_docs == 2


def test_marginals_by_hand() -> None:
    t = build_stratum_table(_dataset(), "contract", "ALL", ("a", "b"))
    # RU: d1 (0.625+1)/2 = 0.8125 ; d2 (1+0)/2 = 0.5 -> 0.65625
    assert language_marginal(t, "RU") == pytest.approx(0.65625)
    # S: d1 (0.625+0+1)/3 ; d2 (1+0.75+1)/3 -> (0.541666.. + 0.916666..)/2 = 0.7291666..
    assert terminology_marginal(t, "S") == pytest.approx(0.7291666667)


def test_contrast_estimates_by_hand() -> None:
    res = analyze(_dataset(), bootstrap_seed=1, b=200, fields=FIELDS, variants=("ALL",))
    # C2 KZ_S - RU_S: d1 0-0.625 = -0.625 ; d2 0.75-1 = -0.25 ; mean -0.4375 -> -43.75 pp
    assert _c(res, "ALL", "C2").estimate_pp == pytest.approx(-43.75)
    # C3 MIX_S - RU_S: d1 1-0.625 = 0.375 ; d2 1-1 = 0 -> 0.1875 -> 18.75 pp
    c3 = _c(res, "ALL", "C3")
    assert c3.estimate_pp == pytest.approx(18.75)
    assert (c3.n_neg, c3.n_zero, c3.n_pos) == (0, 1, 1)
    # C1: d1 ((1+1+1) - (0.625+0+1))/3 = 0.458333 ; d2 ((0+1+1) - (1+0.75+1))/3 = -0.25
    # mean 0.1041666.. -> 10.41666.. pp
    assert _c(res, "ALL", "C1").estimate_pp == pytest.approx(10.4166666667)
    # S1 RU_V - RU_S: d1 1-0.625 = 0.375 ; d2 0-1 = -1 -> -0.3125 -> -31.25 pp
    s1 = _c(res, "ALL", "S1")
    assert s1.estimate_pp == pytest.approx(-31.25)
    assert (s1.n_neg, s1.n_zero, s1.n_pos) == (1, 0, 1)
    # X3 ((KZ_S+KZ_V)/2 - (RU_S+RU_V)/2): d1 0.5-0.8125 = -0.3125 ; d2 0.875-0.5 = 0.375
    # mean 0.03125 -> 3.125 pp
    assert _c(res, "ALL", "X3").estimate_pp == pytest.approx(3.125)
    # X1 (KZ_V-KZ_S)-(RU_V-RU_S): d1 (1-0)-(1-0.625) = 0.625 ; d2 (1-0.75)-(0-1) = 1.25
    # mean 0.9375 -> 93.75 pp
    assert _c(res, "ALL", "X1").estimate_pp == pytest.approx(93.75)


def test_per_field_contrast_and_family_labels() -> None:
    res = analyze(_dataset(), bootstrap_seed=1, b=200, fields=FIELDS, variants=("ALL",))
    # field a, C2: d1 0-0.5 = -0.5 ; d2 1-1 = 0 -> -0.25 -> -25 pp
    ca = _c(res, "ALL", "C2", "a")
    assert ca.estimate_pp == pytest.approx(-25.0)
    assert ca.family == "secondary" and ca.p_holm is None and ca.decision == ""
    # field a, S1 RU_V - RU_S: d1 1-0.5 = 0.5 ; d2 0-1 = -1 -> -0.25 -> -25 pp
    sa = _c(res, "ALL", "S1", "a")
    assert sa.estimate_pp == pytest.approx(-25.0)
    assert sa.family == "secondary"  # per-field versions of a primary contrast are secondary
    # D12/D32: per-language terminology effects are primary, pooled/language contrasts secondary
    assert [_c(res, "ALL", c).family for c in ("S1", "S2", "S3")] == ["primary"] * 3
    assert [_c(res, "ALL", c).family for c in ("C1", "C2", "C3")] == ["secondary"] * 3
    assert _c(res, "ALL", "X1").family == "exploratory"
    for cid in ("C1", "C2", "C3", "X1"):  # no confirmatory decision outside the primary family
        r = _c(res, "ALL", cid)
        assert r.p_holm is None and r.decision == ""


def test_contrast_weights_sum_to_zero_and_ids() -> None:
    assert [c.id for c in CONTRASTS] == ["S1", "S2", "S3", "C1", "C2", "C3", "X1", "X2", "X3", "X4"]
    assert PRIMARY_IDS == ("S1", "S2", "S3")
    assert EXPECTED_SIGN == {"S1": -1, "S2": -1, "S3": -1}
    assert all(sum(c.weights.values()) == 0 for c in CONTRASTS)


def test_ci_bounds_ordering_and_columns() -> None:
    res = analyze(_dataset(), bootstrap_seed=1, b=200, fields=FIELDS, variants=("ALL",))
    for r in res.contrasts:
        assert r.ci_low_pp is not None and r.ci_high_pp is not None
        assert r.ci_low_pp <= r.ci_high_pp
        assert r.B == 200 and r.bootstrap_seed == 1 and r.n_docs == 2


def test_excl_infra_vs_all() -> None:
    rows = _dataset(infra_d1_ru_s_r1=True)
    t_all = build_stratum_table(rows, "contract", "ALL", ("a", "b"))
    t_ex = build_stratum_table(rows, "contract", "EXCL_INFRA", ("a", "b"))
    # ALL: rep1 scores 0 -> a_a = 0.5, a_b = (0.5 + 0)/2 = 0.25 -> A = 0.375
    assert t_all.M[0, 0] == pytest.approx(0.375)
    # EXCL_INFRA: only rep0 -> a_a = 1, a_b = 0.5 -> A = 0.75, one rep used
    assert t_ex.M[0, 0] == pytest.approx(0.75)
    assert t_ex.n_reps[0, 0] == 1 and t_all.n_reps[0, 0] == 2


def test_excl_infra_drops_excerpt_when_all_reps_infra() -> None:
    rows = [
        dataclasses.replace(r, error_category="infra_failure", is_correct=False)
        if (r.sample_id, r.condition) == ("d1", "KZ_S")
        else r
        for r in _dataset()
    ]
    res = analyze(rows, bootstrap_seed=1, b=200, fields=FIELDS)
    # ALL still counts d1 KZ_S as 0
    assert _c(res, "ALL", "C2").n_docs == 2
    c2 = _c(res, "EXCL_INFRA", "C2")
    assert c2.n_docs == 1
    assert c2.estimate_pp == pytest.approx(-25.0)  # only d2: 0.75 - 1
    # contrasts not involving KZ_S keep both docs
    assert _c(res, "EXCL_INFRA", "C3").n_docs == 2
    assert _acc(res, "EXCL_INFRA", "KZ_S").n_docs == 1
    assert _acc(res, "EXCL_INFRA", "KZ_S").accuracy == pytest.approx(0.75)
    dc = [
        r
        for r in res.doc_condition
        if r.analysis_variant == "EXCL_INFRA"
        and r.sample_id == "d1"
        and r.condition == "KZ_S"
        and r.field_name == MACRO
    ]
    assert dc[0].accuracy is None and dc[0].n_reps_used == 0


def test_incomplete_run_refused_under_all() -> None:
    rows = [r for r in _dataset() if not (r.sample_id == "d1" and r.condition == "KZ_V")]
    with pytest.raises(ValueError, match="incomplete"):
        build_stratum_table(rows, "contract", "ALL", ("a", "b"))


def test_byte_identical_rerun() -> None:
    r1 = analyze(_dataset(), bootstrap_seed=2024, b=300, fields=FIELDS)
    r2 = analyze(_dataset(), bootstrap_seed=2024, b=300, fields=FIELDS)
    assert repr(r1) == repr(r2)
    r3 = analyze(_dataset(), bootstrap_seed=2025, b=300, fields=FIELDS)
    assert repr(r1) != repr(r3)


# --- Holm / decision labels on constructed 15-excerpt strata -----------------------------------


def _effect_dataset(deltas: dict[str, float]) -> list[FieldScoreRow]:
    """15 excerpts x 6 conditions x 1 rep; field 'a' has 4 units. Baseline all correct; condition
    k loses ``deltas[k]`` * 4 units (multiples of .25) uniformly across excerpts."""
    rows: list[FieldScoreRow] = []
    for i in range(15):
        for k in CONDITIONS:
            wrong = round(deltas.get(k, 0.0) * 4)
            a = [0] * wrong + [1] * (4 - wrong)
            rows += _rows(f"s{i:02d}", k, 0, a, [1])[0:4]  # 4 'a' units only
    return rows


def test_decisions_supported_not_supported_contradicted() -> None:
    fields = {"contract": ("a",)}
    # within-language terminology effects: RU_V lower than RU_S by .25, KZ_V lower than KZ_S by
    # .5, MIX_V equal to MIX_S
    lower = {"RU_V": 0.25, "KZ_V": 0.5}
    res = analyze(_effect_dataset(lower), 5, 400, fields, variants=("ALL",))
    s1, s2, s3 = (_c(res, "ALL", c) for c in PRIMARY_IDS)
    assert s1.estimate_pp == pytest.approx(-25.0)
    assert s2.estimate_pp == pytest.approx(-50.0)
    assert s3.estimate_pp == pytest.approx(0.0)
    # constant effects: degenerate CI = point; p_boot = 2/(B+1) (or 1 for zero effect)
    assert s2.ci_low_pp == s2.ci_high_pp == s2.estimate_pp
    assert s2.p_boot == pytest.approx(2 / 401)
    assert s3.p_boot == 1.0
    # Holm over m = 3 primary tests: sorted p = [2/401, 2/401, 1] -> 3p, 2p->max, 1
    assert s1.p_holm == pytest.approx(3 * 2 / 401)
    assert s2.p_holm == pytest.approx(3 * 2 / 401)
    assert s3.p_holm == 1.0
    assert (s1.decision, s2.decision, s3.decision) == ("supported", "supported", "not_supported")
    assert s2.n_neg == 15 and s2.n_pos == 0
    # secondary contrasts: estimate and CI only, never a decision
    c1 = _c(res, "ALL", "C1")  # (-25 - 50 + 0)/3 pp
    assert c1.estimate_pp == pytest.approx(-25.0) and c1.family == "secondary"
    assert c1.p_holm is None and c1.decision == ""
    # C2 KZ_S - RU_S = 0 and C3 = 0 here (STANDARD conditions untouched)
    assert _c(res, "ALL", "C2").estimate_pp == pytest.approx(0.0)

    # RU_S and KZ_S lower than their VARIANTs: both terminology effects are positive = opposite
    # to H1's direction -> "contradicted"; MIX unchanged
    higher = {"RU_S": 0.5, "KZ_S": 0.25}
    res2 = analyze(_effect_dataset(higher), 5, 400, fields, variants=("ALL",))
    assert _c(res2, "ALL", "S1").estimate_pp == pytest.approx(50.0)
    assert _c(res2, "ALL", "S2").estimate_pp == pytest.approx(25.0)
    assert (
        _c(res2, "ALL", "S1").decision,
        _c(res2, "ALL", "S2").decision,
        _c(res2, "ALL", "S3").decision,
    ) == ("contradicted", "contradicted", "not_supported")
    # the language-difference contrasts are secondary now: no decision even when large
    # C2 KZ_S - RU_S = 0.75 - 0.5 = +25 pp
    assert _c(res2, "ALL", "C2").estimate_pp == pytest.approx(25.0)
    assert _c(res2, "ALL", "C2").decision == ""


def test_holm_family_spans_both_strata() -> None:
    fields = {"contract": ("a",), "boq": ("a",)}
    lower = {"KZ_V": 0.5}
    rows = _effect_dataset(lower) + [
        dataclasses.replace(r, doc_type="boq", sample_id="b" + r.sample_id)
        for r in _effect_dataset(lower)
    ]
    res = analyze(rows, 5, 400, fields, variants=("ALL",))
    prim = [r for r in res.contrasts if r.family == "primary"]
    assert len(prim) == 6 and all(r.field_name == MACRO for r in prim)
    assert {r.contrast_id for r in prim} == {"S1", "S2", "S3"}
    assert {r.doc_type for r in prim} == {"contract", "boq"}
    # six tests: S2 x2 significant (p = 2/401), four zero effects (p = 1); Holm multiplier 6
    holm = {(r.doc_type, r.contrast_id): r.p_holm for r in prim}
    assert holm[("contract", "S2")] == pytest.approx(6 * 2 / 401)
    assert holm[("boq", "S2")] == pytest.approx(6 * 2 / 401)
    assert holm[("contract", "S1")] == 1.0 and holm[("boq", "S3")] == 1.0


# --- BoQ description: primary macro + 5-field sensitivity --------------------------------------

BOQ_FIELDS = {"boq": ("a", "description")}


def _boq_rows(
    desc_wrong: set[tuple[str, str]], docs: tuple[str, ...] = ("d1", "d2")
) -> list[FieldScoreRow]:
    """Two BoQ excerpts, 1 rep; `a` always correct, `description` (1 unit) wrong where listed."""
    out: list[FieldScoreRow] = []
    for d in docs:
        for k in CONDITIONS:
            for fname in ("a", "description"):
                ok = not (fname == "description" and (d, k) in desc_wrong)
                out.append(
                    FieldScoreRow(
                        f"{d}-{k}", d, "boq", k, "RU", "STANDARD", 0, fname, "L1", "order",
                        "x", False, "x", "x", True, ok, "none" if ok else "incorrect", "1.2.0",
                    )
                )  # fmt: skip
    return out


def test_description_in_primary_macro_with_five_field_sensitivity() -> None:
    # description wrong in RU_V for d1 and d2, and in KZ_V for d1 only
    wrong = {("d1", "RU_V"), ("d2", "RU_V"), ("d1", "KZ_V")}
    res = analyze(
        _boq_rows(wrong), 3, 200, BOQ_FIELDS, variants=("ALL",), expected_units=None, repetitions=1
    )
    # 6-field-style macro (here fields a + description): A(RU_V) = (1 + 0)/2 = 0.5 per excerpt
    s1 = _c(res, "ALL", "S1", MACRO, "boq")
    assert s1.estimate_pp == pytest.approx(-50.0) and s1.family == "primary"
    # S2: d1 KZ_V = 0.5 vs KZ_S 1 -> -0.5 ; d2 0 -> mean -0.25 -> -25 pp
    assert _c(res, "ALL", "S2", MACRO, "boq").estimate_pp == pytest.approx(-25.0)
    # the description field alone: S1 = -100 pp
    assert _c(res, "ALL", "S1", "description", "boq").estimate_pp == pytest.approx(-100.0)
    # sensitivity variant: macro over `a` only -> description errors vanish, all effects 0
    for cid in ("S1", "S2", "S3", "C1", "C2", "C3", "X1"):
        r = _c(res, "ALL_BOQ5", cid, MACRO, "boq")
        assert r.estimate_pp == pytest.approx(0.0)
        assert r.family == "sensitivity" and r.p_holm is None and r.decision == ""
    sens = [r for r in res.contrasts if r.analysis_variant == "ALL_BOQ5"]
    assert {r.field_name for r in sens} == {MACRO}  # macro-only: no duplicated per-field rows
    assert {r.field_name for r in res.doc_condition if r.analysis_variant == "ALL_BOQ5"} == {MACRO}
    # sensitivity rows never enter the Holm family: still exactly S1-S3 x boq
    assert len([r for r in res.contrasts if r.family == "primary"]) == 3


def test_sensitivity_requires_description_and_is_paired_with_main_resampling() -> None:
    # without `description` among the analysed fields there is nothing to drop: no extra variant
    res = analyze(_boq_rows(set()), 3, 200, {"boq": ("a",)}, variants=("ALL",), repetitions=1)
    assert {r.analysis_variant for r in res.contrasts} == {"ALL"}
    # same seed/stratum -> the sensitivity macro on `a`-only equals the main `a` field statistics
    res2 = analyze(
        _boq_rows({("d1", "RU_V")}), 3, 200, BOQ_FIELDS, variants=("ALL",), repetitions=1
    )
    main_a = _c(res2, "ALL", "S1", "a", "boq")
    sens = _c(res2, "ALL_BOQ5", "S1", MACRO, "boq")
    assert (sens.estimate_pp, sens.ci_low_pp, sens.ci_high_pp, sens.p_boot) == (
        main_a.estimate_pp, main_a.ci_low_pp, main_a.ci_high_pp, main_a.p_boot
    )  # fmt: skip


def test_default_boq_primary_fields_and_sensitivity_set() -> None:
    from qurylys.evaluation.models import (
        BOQ_ALL_FIELDS,
        BOQ_SENSITIVITY_FIELDS,
        CONTRACT_FIELDS,
        PRIMARY_FIELDS,
    )

    assert PRIMARY_FIELDS["boq"] == BOQ_ALL_FIELDS and len(BOQ_ALL_FIELDS) == 6
    assert "description" in PRIMARY_FIELDS["boq"]
    assert BOQ_SENSITIVITY_FIELDS == ("item_code", "unit", "quantity", "unit_price", "line_total")
    assert PRIMARY_FIELDS["contract"] == CONTRACT_FIELDS and len(CONTRACT_FIELDS) == 7


# --- error categories --------------------------------------------------------------------------


def test_error_category_table_zero_counts_and_denominator() -> None:
    rows = _rows("d1", "RU_S", 0, [1], [1, 0]) + _rows(
        "d1", "RU_S", 1, [0], [1, 1], "infra_failure"
    )
    tab = error_category_table(rows)
    all_rows = [r for r in tab if r.field_name == "__all__"]
    assert [r.error_category for r in all_rows] == [
        "infra_failure",
        "invalid_json",
        "none",
        "missing",
        "wrong_field",
        "hallucinated",
        "incorrect",
    ]
    assert all(r.denominator == 6 for r in all_rows)  # 3 units + 3 units
    counts = {r.error_category: r.count for r in all_rows}
    assert counts == {
        "infra_failure": 3,
        "invalid_json": 0,
        "none": 2,
        "missing": 0,
        "wrong_field": 0,
        "hallucinated": 0,
        "incorrect": 1,
    }
    assert sum(counts.values()) == 6
    assert next(r for r in all_rows if r.error_category == "none").proportion == pytest.approx(
        2 / 6
    )
