from __future__ import annotations

from qurylys.evaluation.models import FieldScoreRow
from qurylys.research.analysis import response_consistency


def _r(
    doc: str,
    rep: int,
    pred: str | None,
    *,
    sample: str = "s1",
    term: str = "STANDARD",
    lang: str = "RU",
    field: str = "price",
    line: str = "",
    cat: str = "none",
    dtype: str = "contract",
) -> FieldScoreRow:
    return FieldScoreRow(
        call_id=f"{sample}-{term}-{rep}",
        sample_id=sample,
        doc_type=dtype,
        condition=f"{lang}-{term}",
        language=lang,
        terminology=term,
        repetition=rep,
        field_name=field,
        line_key=line,
        match_method="exact",
        gold_canonical="x",
        gold_not_present=False,
        predicted_raw=pred or "",
        predicted_canonical=pred,
        grounded=None,
        is_correct=True,
        error_category=cat,
        scoring_version="t",
    )


def _row(rows, lang, term, dtype="contract"):  # type: ignore[no-untyped-def]
    return next(
        r
        for r in response_consistency(rows, 3)
        if (r.doc_type, r.language, r.terminology) == (dtype, lang, term)
    )


def test_all_consistent() -> None:
    rows = [_r("a", i, "10") for i in range(3)]
    r = _row(rows, "RU", "STANDARD")
    assert (r.n_positions, r.n_consistent, r.share, r.n_incomplete) == (1, 1, 1.0, 0)


def test_one_differing_run() -> None:
    rows = [_r("a", 0, "10"), _r("a", 1, "10"), _r("a", 2, "11")]
    r = _row(rows, "RU", "STANDARD")
    assert (r.n_positions, r.n_consistent, r.share) == (1, 0, 0.0)


def test_invalid_json_is_none_and_consistent_with_none() -> None:
    same = [_r("a", i, None, cat="invalid_json") for i in range(3)]
    assert _row(same, "RU", "STANDARD").n_consistent == 1
    mixed = [_r("a", 0, "10"), _r("a", 1, None, cat="invalid_json"), _r("a", 2, "10")]
    assert _row(mixed, "RU", "STANDARD").n_consistent == 0


def test_infra_failure_is_incomplete() -> None:
    rows = [_r("a", 0, "10"), _r("a", 1, "10"), _r("a", 2, None, cat="infra_failure")]
    rows += [_r("a", i, "5", sample="s2") for i in range(3)]
    r = _row(rows, "RU", "STANDARD")
    assert (r.n_positions, r.n_consistent, r.n_incomplete) == (1, 1, 1)
    assert r.share == 1.0
    assert r.share_incomplete_as_inconsistent == 0.5


def test_missing_repetition_is_incomplete() -> None:
    rows = [_r("a", 0, "10"), _r("a", 1, "10")]
    r = _row(rows, "RU", "STANDARD")
    assert (r.n_positions, r.n_incomplete, r.share) == (0, 1, None)


def test_boq_lines_are_separate_positions_and_pooling() -> None:
    rows: list[FieldScoreRow] = []
    for i in range(3):
        rows.append(_r("a", i, "1", dtype="boq", line="L1", field="qty"))
        rows.append(_r("a", i, "2" if i == 2 else "3", dtype="boq", line="L2", field="qty"))
        rows.append(_r("a", i, "7", dtype="boq", line="L1", field="qty", term="VARIANT", lang="KK"))
    out = response_consistency(rows, 3)
    r = _row(rows, "RU", "STANDARD", "boq")
    assert (r.n_positions, r.n_consistent, r.share) == (2, 1, 0.5)
    pooled = _row(rows, "POOLED", "VARIANT", "boq")
    assert (pooled.n_positions, pooled.n_consistent) == (1, 1)
    # deterministic: per-language rows first, pooled rows last, sorted
    assert [(x.language, x.terminology) for x in out] == [
        ("KK", "VARIANT"),
        ("RU", "STANDARD"),
        ("POOLED", "STANDARD"),
        ("POOLED", "VARIANT"),
    ]
    assert out == response_consistency(list(reversed(rows)), 3)


def test_all_none_consistency_is_reported_separately() -> None:
    rows = [_r("a", i, None, cat="invalid_json") for i in range(3)]  # 3x invalid JSON
    rows += [_r("a", i, "10", sample="s2") for i in range(3)]  # consistent value
    rows += [_r("a", i, None, sample="s3", cat="missing") for i in range(2)]
    rows += [_r("a", 2, "10", sample="s3")]  # None, None, value: inconsistent
    rows += [_r("a", i, None, sample="s4", cat="invalid_json") for i in range(2)]
    rows += [_r("a", 2, None, sample="s4", cat="infra_failure")]  # incomplete: excluded
    r = _row(rows, "RU", "STANDARD")
    assert (r.n_positions, r.n_consistent, r.n_consistent_all_none, r.n_incomplete) == (3, 2, 1, 1)
    assert r.share == 2 / 3
    pooled = _row(rows, "POOLED", "STANDARD")
    assert pooled.n_consistent_all_none == 1


def test_consistency_csv_has_the_all_none_column(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import csv

    from qurylys.research.analysis import CONSISTENCY_CSV, CONSISTENCY_NOTE, _write_consistency

    rows = [_r("a", i, None, cat="invalid_json") for i in range(3)]
    _write_consistency(tmp_path, response_consistency(rows, 3))
    with (tmp_path / CONSISTENCY_CSV).open(encoding="utf-8") as fh:
        out = list(csv.DictReader(fh))
    assert out[0]["n_consistent_all_none"] == "1" and out[0]["n_consistent"] == "1"
    assert "ALL THREE" in CONSISTENCY_NOTE and "n_consistent_all_none" in CONSISTENCY_NOTE
