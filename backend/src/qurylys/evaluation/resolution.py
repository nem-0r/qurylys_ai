"""Pure gold resolution for one annotated unit (document, field, line_key).

Rule (same as research gold, RESEARCH_DESIGN 7): the latest adjudicator label wins; otherwise
annotators A and B must agree on (flag, canonical value); otherwise the unit is ``disputed``
(adjudication queue). A unit that only one annotator has labelled while the other has not yet
submitted the document is ``pending``. In a single-annotator task (``single=True``) the
submitted A label alone resolves the unit (``resolved_single``); no agreement exists to
measure. An ambiguous resolution is ``excluded`` (never scored).
No gold value is ever invented.
"""

from __future__ import annotations

from dataclasses import dataclass

FLAG_VALUE = "value"
FLAG_NOT_PRESENT = "not_present"
FLAG_AMBIGUOUS = "ambiguous"

AGREED = "agreed"
ADJUDICATED = "adjudicated"
EXCLUDED = "excluded"
DISPUTED = "disputed"
PENDING = "pending"
RESOLVED_SINGLE = "resolved_single"  # single-annotator task: the latest submitted A label
RESOLVED_STATUSES = (AGREED, ADJUDICATED, RESOLVED_SINGLE)


@dataclass(frozen=True)
class LabelView:
    flag: str
    canonical: str | None

    @property
    def signature(self) -> tuple[str, str | None]:
        return (self.flag, self.canonical if self.flag == FLAG_VALUE else None)


@dataclass(frozen=True)
class Resolution:
    status: str  # agreed | adjudicated | resolved_single | excluded | disputed | pending
    flag: str | None = None
    canonical: str | None = None

    @property
    def is_gold(self) -> bool:
        """Resolved and scoreable (excluded/disputed/pending units are not)."""
        return self.status in RESOLVED_STATUSES


def resolve_unit(
    a: LabelView | None,
    b: LabelView | None,
    adjudicator: LabelView | None,
    *,
    a_submitted: bool,
    b_submitted: bool,
    single: bool = False,
) -> Resolution:
    chosen: LabelView | None
    if adjudicator is not None:
        chosen, status = adjudicator, ADJUDICATED
    elif single:
        if a is None:
            return Resolution(PENDING)
        chosen, status = a, RESOLVED_SINGLE
    elif a is not None and b is not None:
        if a.signature != b.signature:
            return Resolution(DISPUTED)
        chosen, status = a, AGREED
    elif a_submitted and b_submitted:
        return Resolution(DISPUTED)  # both done, but only one of them labelled this unit
    else:
        return Resolution(PENDING)
    if chosen.flag == FLAG_AMBIGUOUS:
        return Resolution(EXCLUDED, FLAG_AMBIGUOUS, None)
    return Resolution(status, chosen.flag, chosen.canonical if chosen.flag == FLAG_VALUE else None)
