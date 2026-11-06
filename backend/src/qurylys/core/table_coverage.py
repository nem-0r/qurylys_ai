"""Which pages of a document were NOT read for tables (structured, bounded, replayable).

The pipeline knows exactly which pages it skipped (beyond the page cap, past the time budget,
failed, or scanned). That set is stored with the attempt's stage-error JSON under
``COVERAGE_KEY`` as page ranges, so downstream consumers (validation carry-forward) never
need to parse the human message. ``legacy_unread_pages`` is a backward-compatible fallback
for runs persisted before the structured field existed.
"""

import re
from collections.abc import Iterable, Mapping
from typing import Any

# Reserved key inside JobAttempt.error. It is not a stage: readers must skip it.
COVERAGE_KEY = "_tables_coverage"

_CAP = re.compile(
    r"limit_exceeded: table_page_cap: only the first (\d+) of (\d+) pages "
    r"were scanned for tables \(\d+ skipped; limit \d+, configurable via [A-Za-z0-9_]+\)"
)
_SCANNED = re.compile(
    r"unsupported: scanned page\(s\) \[([\d,\s]*)\] not read for tables "
    r"\(OCR table geometry is not supported\); the BoQ is incomplete"
)
_NUMERIC = re.compile(r"numeric_out_of_range: [^;]*?\([^)]*\); values rejected[^;]*")


def to_ranges(pages: Iterable[int]) -> list[list[int]]:
    ranges: list[list[int]] = []
    for p in sorted(set(pages)):
        if ranges and p == ranges[-1][1] + 1:
            ranges[-1][1] = p
        else:
            ranges.append([p, p])
    return ranges


def build_coverage(unread: Iterable[int]) -> dict[str, Any]:
    return {"unread_ranges": to_ranges(unread)}


def unread_pages(coverage: object) -> frozenset[int] | None:
    """Pages not read, or None when the stored value is missing/malformed (= unknown)."""
    if not isinstance(coverage, Mapping):
        return None
    ranges = coverage.get("unread_ranges")
    if not isinstance(ranges, list):
        return None
    pages: set[int] = set()
    for item in ranges:
        if (
            not isinstance(item, list)
            or len(item) != 2
            or not all(isinstance(x, int) and not isinstance(x, bool) for x in item)
            or item[0] > item[1]
        ):
            return None
        pages.update(range(item[0], item[1] + 1))
    return frozenset(pages)


def legacy_unread_pages(message: str) -> frozenset[int] | None:
    """Fallback for runs without the structured field: recognise ONLY the two known bounded
    messages. Any other text left over (time budget, page failure, ...) means unknown."""
    pages: set[int] = set()
    for m in _CAP.finditer(message):
        pages.update(range(int(m.group(1)) + 1, int(m.group(2)) + 1))
    for m in _SCANNED.finditer(message):
        pages.update(int(x) for x in re.findall(r"\d+", m.group(1)))
    rest = _NUMERIC.sub("", _SCANNED.sub("", _CAP.sub("", message)))
    if any(part.strip() for part in rest.split(";")) or not pages:
        return None
    return frozenset(pages)
