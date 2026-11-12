"""Low-confidence headers: a table must show units or line arithmetic to stay a BoQ."""

from __future__ import annotations

from qurylys.document_processing.tables.extract import Cell, TableRow, _gate_schema

ROLES = {0: "description", 1: "unit", 2: "quantity", 3: "unit_price", 4: "line_total"}


def _rows(data: list[list[str]]) -> list[TableRow]:
    return [TableRow(1, tuple(Cell(t, None) for t in r), (0.0, 0.0, 1.0, 1.0)) for r in data]


# worker-count table of a construction-organisation section (synthetic look-alike)
WORKERS = [
    ["- рабочих", "1", "1539,7", "192,46", "8"],
    ["- машинистов", "лесными культурами", "17,82", "2,23", "1"],
    ["- рабочих", "1", "6362,05", "795,26", "20"],
    ["- машинистов", "1", "73,63", "9,2", "1"],
    ["- рабочих", "1", "18293,3", "2286,66", "46"],
]

# a real-looking item table whose header mapped badly but whose rows carry units
ITEMS = [
    ["Кладка стен", "м3", "14", "779", "10 906"],
    ["Монтаж опор", "шт", "0,056", "5671", "318"],
    ["Окраска", "м2", "19,08", "1958", "37 359"],
    ["Засыпка", "м3", "17", "8427", "143 259"],
    ["Штукатурка", "м2", "45,61", "1468", "66 955"],
]


def test_numeric_rows_without_units_or_arithmetic_are_not_a_boq() -> None:
    assert _gate_schema("item", ROLES, _rows(WORKERS), confidence=0.43) == "unrelated"


def test_rows_with_units_stay_a_boq() -> None:
    assert _gate_schema("item", ROLES, _rows(ITEMS), confidence=0.43) == "item"


def test_rows_proven_by_arithmetic_stay_a_boq_without_units() -> None:
    no_units = [[d, "", q, p, t] for d, _, q, p, t in ITEMS]
    assert _gate_schema("item", ROLES, _rows(no_units), confidence=0.43) == "item"


def test_a_confident_header_is_not_gated_by_units() -> None:
    assert _gate_schema("item", ROLES, _rows(WORKERS), confidence=1.0) == "item"
