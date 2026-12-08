"""BoQ line matching (RESEARCH_DESIGN §9)."""

from qurylys.evaluation.boq_matching import match_lines


def _pairs(r):  # type: ignore[no-untyped-def]
    return [(m.gold_index, m.pred_index, m.method) for m in r.matches]


def test_exact_order_by_item_code() -> None:
    r = match_lines(["1", "2", "3"], ["1", "2", "3"])
    assert _pairs(r) == [(0, 0, "item_code"), (1, 1, "item_code"), (2, 2, "item_code")]
    assert r.n_spurious == 0 and r.n_matched == 3


def test_reordered_prediction_matched_by_code() -> None:
    r = match_lines(["1", "2"], ["2", "1"])
    assert _pairs(r) == [(0, 1, "item_code"), (1, 0, "item_code")]


def test_dropped_line_is_unmatched() -> None:
    r = match_lines(["1", "2", "3", "4"], ["1", "3", "4"])
    assert _pairs(r) == [
        (0, 0, "item_code"),
        (1, None, "unmatched"),
        (2, 1, "item_code"),
        (3, 2, "item_code"),
    ]
    assert r.n_spurious == 0 and r.n_matched == 3


def test_merged_lines_leave_gold_unmatched() -> None:
    # model merged lines 2 and 3 into one line coded "2": gold 3 has nothing left
    r = match_lines(["1", "2", "3"], ["1", "2"])
    assert r.matches[2].pred_index is None
    assert r.n_spurious == 0


def test_spurious_line_counted_not_matched() -> None:
    r = match_lines(["1", "2"], ["1", "99", "2"])
    assert _pairs(r) == [(0, 0, "item_code"), (1, 2, "item_code")]
    assert r.spurious == (1,) and r.n_spurious == 1 and r.n_pred == 3


def test_fallback_by_order_pairs_leftovers_positionally() -> None:
    r = match_lines(["1", "2", "3"], ["1", None, "x3"])
    assert _pairs(r) == [(0, 0, "item_code"), (1, 1, "order"), (2, 2, "order")]


def test_fallback_by_order_with_fewer_predictions() -> None:
    r = match_lines(["1", "2", "3"], [None, ""])
    assert _pairs(r) == [(0, 0, "order"), (1, 1, "order"), (2, None, "unmatched")]


def test_fallback_by_order_with_more_predictions_gives_spurious() -> None:
    r = match_lines(["1"], ["7", "8", "9"])
    assert _pairs(r) == [(0, 0, "order")]
    assert r.spurious == (1, 2)


def test_pass1_precedes_order_fallback() -> None:
    # gold 2 is matched by code to pred idx 0 even though positionally it would pair with idx 1
    r = match_lines(["1", "2"], ["2", "zzz"])
    assert _pairs(r) == [(0, 1, "order"), (1, 0, "item_code")]


def test_duplicate_codes_use_first_unmatched_in_order() -> None:
    r = match_lines(["1", "1"], ["1", "1"])
    assert _pairs(r) == [(0, 0, "item_code"), (1, 1, "item_code")]


def test_prediction_codes_are_normalised() -> None:
    r = match_lines(["1.1", "A-2"], ["№ 1.1.", "А-2"])  # Cyrillic А
    assert [m.method for m in r.matches] == ["item_code", "item_code"]


def test_empty_cases() -> None:
    assert match_lines([], []).matches == ()
    r = match_lines([], ["1"])
    assert r.spurious == (0,)
    r2 = match_lines(["1"], [])
    assert _pairs(r2) == [(0, None, "unmatched")]


def test_deterministic() -> None:
    a = match_lines(["1", "2", "3"], ["3", "x", "1", "y"])
    b = match_lines(["1", "2", "3"], ["3", "x", "1", "y"])
    assert a == b


def test_order_fallback_skips_lines_flagged_as_not_item_rows() -> None:
    # model emitted the section heading as a line first and got the item code wrong
    r = match_lines(["01-01-001"], ["Раздел 1", "01-01-999"], [False, True])
    assert _pairs(r) == [(0, 1, "order")]
    assert r.spurious == (0,)
    # without flags (annotation metrics, MATCHING 1.0.0 behaviour) the heading is paired
    assert _pairs(match_lines(["01-01-001"], ["Раздел 1", "01-01-999"])) == [(0, 0, "order")]


def test_item_code_match_wins_over_flags_and_only_heading_left_is_unmatched() -> None:
    r = match_lines(["7"], ["7"], [False])
    assert _pairs(r) == [(0, 0, "item_code")]
    r = match_lines(["7"], ["Раздел 1"], [False])
    assert _pairs(r) == [(0, None, "unmatched")] and r.n_spurious == 1


def test_flags_must_align_with_predicted_lines() -> None:
    import pytest

    with pytest.raises(ValueError):
        match_lines(["1"], ["1", "2"], [True])
