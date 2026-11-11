"""Pure confusion-matrix metrics for product annotation scoring (no DB, no I/O).

Outcome per scored unit (gold vs system canonical value):
- ``tp``          gold has a value and the system value equals it
- ``fp_wrong``    gold has a value and the system gave a different value
- ``fp_spurious`` gold is not_present and the system gave a value
- ``fn``          gold has a value and the system found nothing
- ``tn``          gold is not_present and the system found nothing
precision = tp / (tp + fp); recall = tp / (tp + fp_wrong + fn) (all units where gold has a
value); accuracy = (tp + tn) / n. Only resolved gold is counted; excluded (ambiguous), disputed
and pending units are tallied separately and never enter n.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from qurylys.evaluation.agreement import wilson_interval
from qurylys.evaluation.boq_matching import METHOD_ITEM_CODE, METHOD_UNMATCHED, match_lines
from qurylys.evaluation.models import BOQ_ALL_FIELDS

TP, FP_WRONG, FP_SPURIOUS, FN, TN = "tp", "fp_wrong", "fp_spurious", "fn", "tn"
GOLD, EXCLUDED, DISPUTED, PENDING = "gold", "excluded", "disputed", "pending"


@dataclass(frozen=True)
class GoldUnit:
    """Gold for one unit. ``kind`` is gold (resolved) | excluded | disputed | pending;
    ``canonical`` None under kind=gold means not_present."""

    kind: str
    canonical: str | None = None


def classify(gold: str | None, pred: str | None) -> str:
    if gold is None:
        return TN if pred is None else FP_SPURIOUS
    if pred is None:
        return FN
    return TP if pred == gold else FP_WRONG


@dataclass
class Counts:
    tp: int = 0
    fp_wrong: int = 0
    fp_spurious: int = 0
    fn: int = 0
    tn: int = 0
    excluded: int = 0
    disputed: int = 0
    pending: int = 0

    def add(self, unit: GoldUnit, pred: str | None) -> str | None:
        """Tally one unit; returns the outcome (None when the unit is not scored)."""
        if unit.kind == EXCLUDED:
            self.excluded += 1
            return None
        if unit.kind == DISPUTED:
            self.disputed += 1
            return None
        if unit.kind == PENDING:
            self.pending += 1
            return None
        outcome = classify(unit.canonical, pred)
        setattr(self, outcome, getattr(self, outcome) + 1)
        return outcome

    @property
    def n(self) -> int:
        return self.tp + self.fp_wrong + self.fp_spurious + self.fn + self.tn

    def summary(self) -> dict[str, Any]:
        fp = self.fp_wrong + self.fp_spurious
        gold_present = self.tp + self.fp_wrong + self.fn
        pred_present = self.tp + fp
        precision = self.tp / pred_present if pred_present else None
        recall = self.tp / gold_present if gold_present else None
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision is not None and recall is not None and (precision + recall) > 0
            else (0.0 if precision is not None and recall is not None else None)
        )
        accuracy = (self.tp + self.tn) / self.n if self.n else None

        def ci(successes: int, n: int) -> list[float] | None:
            return list(wilson_interval(successes, n)) if n else None

        return {
            "n": self.n,
            "tp": self.tp,
            "fp": fp,
            "fp_wrong": self.fp_wrong,
            "fp_spurious": self.fp_spurious,
            "fn": self.fn,
            "tn": self.tn,
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "accuracy": accuracy,
            "ci95": {
                "precision": ci(self.tp, pred_present),
                "recall": ci(self.tp, gold_present),
                "accuracy": ci(self.tp + self.tn, self.n),
            },
            "excluded_ambiguous": self.excluded,
            "disputed": self.disputed,
            "pending": self.pending,
        }


@dataclass(frozen=True)
class GoldBoqLine:
    line_key: str
    values: Mapping[str, GoldUnit]  # field -> unit (missing field = pending)

    @property
    def item_code(self) -> str | None:
        unit = self.values.get("item_code")
        return unit.canonical if unit is not None and unit.kind == GOLD else None


@dataclass(frozen=True)
class BoqOutcome:
    line_key: str
    field_name: str
    gold: str | None
    pred: str | None
    outcome: str


@dataclass
class BoqScore:
    per_field: dict[str, Counts]
    gold_lines: int = 0
    matched_by_code: int = 0
    matched_by_order: int = 0
    unmatched_gold: int = 0
    spurious_pred: int = 0
    outcomes: list[BoqOutcome] | None = None

    def line_summary(self) -> dict[str, Any]:
        matched = self.matched_by_code + self.matched_by_order
        return {
            "gold_lines": self.gold_lines,
            "matched": matched,
            "matched_by_item_code": self.matched_by_code,
            "matched_by_order": self.matched_by_order,
            "unmatched_gold": self.unmatched_gold,
            "spurious_predicted": self.spurious_pred,
            "line_recall": matched / self.gold_lines if self.gold_lines else None,
            "line_recall_ci95": (
                list(wilson_interval(matched, self.gold_lines)) if self.gold_lines else None
            ),
            "line_recall_by_item_code": (
                self.matched_by_code / self.gold_lines if self.gold_lines else None
            ),
        }


def new_boq_score() -> BoqScore:
    return BoqScore({f: Counts() for f in BOQ_ALL_FIELDS}, outcomes=[])


def score_boq_page(
    score: BoqScore,
    gold_lines: Sequence[GoldBoqLine],
    pred_lines: Sequence[Mapping[str, str | None]],
    on_unit: Callable[[str, str, GoldUnit, str | None], None] | None = None,
) -> None:
    """Match the gold lines of ONE page to the predicted item lines of that page (reuses the
    research matcher: item_code first, then reading order) and tally per-column outcomes on the
    matched lines. ``pred_lines`` hold canonical values per field plus ``item_code_raw`` for
    the matcher; fields absent from a predicted line count as not found. ``on_unit`` (line_key,
    field, gold unit, predicted value) observes every tallied unit, e.g. for breakdowns."""
    result = match_lines(
        [g.item_code for g in gold_lines], [p.get("item_code_raw") for p in pred_lines]
    )
    score.gold_lines += len(gold_lines)
    score.spurious_pred += result.n_spurious
    for m in result.matches:
        if m.method == METHOD_UNMATCHED or m.pred_index is None:
            score.unmatched_gold += 1
            continue
        if m.method == METHOD_ITEM_CODE:
            score.matched_by_code += 1
        else:
            score.matched_by_order += 1
        gold_line = gold_lines[m.gold_index]
        pred = pred_lines[m.pred_index]
        for f in BOQ_ALL_FIELDS:
            unit = gold_line.values.get(f, GoldUnit(PENDING))
            pv = pred.get(f)
            outcome = score.per_field[f].add(unit, pv)
            if on_unit is not None:
                on_unit(gold_line.line_key, f, unit, pv)
            if outcome is not None and score.outcomes is not None:
                score.outcomes.append(
                    BoqOutcome(gold_line.line_key, f, unit.canonical, pv, outcome)
                )
