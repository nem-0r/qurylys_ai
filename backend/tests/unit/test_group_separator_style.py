"""Document-wide thousands-separator style: resolves "938,460" only on unambiguous evidence.

Real failure (public estimate): totals printed "2,750,432", "1,545,281" (comma groups, dot
decimals); "938,460" was read as 938.46 and raised a false x1000 arithmetic error.
"""

from decimal import Decimal

import pytest
from test_cost_components import _lines

from qurylys.document_processing.tables.numbers import (
    infer_group_separator,
    parse_number,
    resolve_grouped,
)


def test_comma_groups_without_decimal_commas_prove_the_style() -> None:
    assert (
        infer_group_separator(["2,750,432", "1,545,281", "8,009,222", "488,076", "15.1688", "4937"])
        == ","
    )


def test_dot_groups_are_symmetric() -> None:
    assert infer_group_separator(["2.750.432", "1.545.281", "1 234,5", "3.456.789"]) == "."


@pytest.mark.parametrize(
    "cells",
    [
        ["2,750,432", "1,545,281", "3,456,789", "0,25"],  # one decimal comma vetoes
        ["2,750,432", "1,545,281"],  # too little evidence
        ["938,460", "125,500", "1,250"],  # ambiguous cells prove nothing
        ["2,750,432", "1,545,281", "3,456,789", "2.750.432", "1.545.281", "3.456.789"],  # both
        [],
    ],
)
def test_no_style_without_clean_evidence(cells: list[str]) -> None:
    assert infer_group_separator(cells) is None


def test_resolve_only_the_ambiguous_shape() -> None:
    assert resolve_grouped("938,460", ",") == Decimal("938460")
    assert resolve_grouped("(938,460)", ",") == Decimal("-938460")
    assert resolve_grouped("12,5", ",") is None  # not ambiguous: a decimal
    assert resolve_grouped("2,750,432", ",") is None  # not ambiguous: already grouped
    assert resolve_grouped("938.460", ",") is None  # other separator
    assert parse_number("938,460").value == Decimal("938.460")  # the parser itself is unchanged


def _row(code: str, qty: str, price: str, total: str) -> list[str]:
    return [code, "Плита для колодцев", "шт", qty, price, total]


def test_boq_lines_resolve_with_document_style() -> None:
    got = _lines(
        [
            _row("01", "32", "85951", "2,750,432"),
            _row("02", "4937", "313", "1,545,281"),
            _row("03", "15314", "523", "8,009,222"),
            _row("04", "20", "46923", "938,460"),
        ]
    )
    last = got[-1]
    assert last.line_total == Decimal("938460")
    assert "group_separator_resolved:line_total" in last.flags
    assert not any(f.startswith("ambiguous") for f in last.flags)


def test_boq_lines_stay_ambiguous_when_document_uses_decimal_commas() -> None:
    got = _lines(
        [
            _row("01", "0,25", "85951", "21 487,75"),
            _row("02", "4937", "313", "1,545,281"),
            _row("03", "15314", "523", "8,009,222"),
            _row("05", "32", "85951", "2,750,432"),
            _row("04", "20", "46923", "938,460"),
        ]
    )
    assert got[-1].line_total == Decimal("938.460")
    assert "ambiguous:line_total" in got[-1].flags
