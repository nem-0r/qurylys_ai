"""Deterministic preparation of research text versions (no models, no network).

- ``anonymize``: rule-based pseudonymization of RU/KZ construction documents.
- ``mixed``: rule-based builder of MIXED (alternating RU/KK) versions.
"""

from qurylys.research.prep.anonymize import (
    AnonymizationReport,
    Pseudonymizer,
    Replacement,
)
from qurylys.research.prep.mixed import (
    MIXED_RULES,
    AlignmentError,
    MixedResult,
    Segment,
    build_mixed,
    split_numbered_clauses,
    split_table_rows,
)

__all__ = [
    "MIXED_RULES",
    "AlignmentError",
    "AnonymizationReport",
    "MixedResult",
    "Pseudonymizer",
    "Replacement",
    "Segment",
    "build_mixed",
    "split_numbered_clauses",
    "split_table_rows",
]
