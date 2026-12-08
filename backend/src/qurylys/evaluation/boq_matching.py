"""Deterministic BoQ line matching (RESEARCH_DESIGN §9)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from qurylys.evaluation.normalize import normalize

MATCHING_VERSION = "1.1.0"  # 1.1.0: pass 2 may skip predicted lines without values

METHOD_ITEM_CODE = "item_code"
METHOD_ORDER = "order"
METHOD_UNMATCHED = "unmatched"


@dataclass(frozen=True)
class LineMatch:
    gold_index: int
    pred_index: int | None
    method: str


@dataclass(frozen=True)
class MatchResult:
    matches: tuple[LineMatch, ...]  # one per gold line, in gold row order
    spurious: tuple[int, ...]  # predicted line indices left unmatched (output order)
    n_pred: int

    @property
    def n_matched(self) -> int:
        return sum(1 for m in self.matches if m.pred_index is not None)

    @property
    def n_spurious(self) -> int:
        return len(self.spurious)


def match_lines(
    gold_item_codes: Sequence[str | None],
    pred_item_codes: Sequence[object],
    pred_is_item_row: Sequence[bool] | None = None,
) -> MatchResult:
    """Match predicted lines to gold lines (§9).

    1. Predicted lines keep output order (index 0..m-1).
    2. Pass 1: for gold lines in row order, take the first unmatched predicted line whose
       ``norm(item_code)`` equals the gold canonical item_code.
    3. Pass 2: remaining gold lines (row order) pair with remaining predicted lines (output
       order) position by position.
    4. Leftover gold -> ``unmatched`` (all fields scored ``missing``); leftover predicted ->
       spurious (counted, no effect on denominators).

    ``pred_is_item_row`` (optional, one flag per predicted line): pass 2 skips lines flagged
    False (e.g. a section heading emitted as a line: no quantity, unit, price or total), so the
    order fallback cannot pair a gold item row with a heading. Skipped lines stay spurious.
    Pass 1 is unaffected (an explicit item-code match wins).
    """
    if pred_is_item_row is not None and len(pred_is_item_row) != len(pred_item_codes):
        raise ValueError("pred_is_item_row must have one flag per predicted line")
    pred_norm = [normalize("item_code", c) for c in pred_item_codes]
    pred_used = [False] * len(pred_norm)
    assigned: dict[int, tuple[int, str]] = {}

    for gi, gcode in enumerate(gold_item_codes):
        if gcode is None:
            continue
        for pi, pc in enumerate(pred_norm):
            if not pred_used[pi] and pc == gcode:
                pred_used[pi] = True
                assigned[gi] = (pi, METHOD_ITEM_CODE)
                break

    rest_gold = [gi for gi in range(len(gold_item_codes)) if gi not in assigned]
    rest_pred = [
        pi
        for pi in range(len(pred_norm))
        if not pred_used[pi] and (pred_is_item_row is None or pred_is_item_row[pi])
    ]
    for gi, pi in zip(rest_gold, rest_pred, strict=False):
        pred_used[pi] = True
        assigned[gi] = (pi, METHOD_ORDER)

    matches = tuple(
        LineMatch(gi, *assigned[gi]) if gi in assigned else LineMatch(gi, None, METHOD_UNMATCHED)
        for gi in range(len(gold_item_codes))
    )
    spurious = tuple(pi for pi in range(len(pred_norm)) if not pred_used[pi])
    return MatchResult(matches, spurious, len(pred_norm))
