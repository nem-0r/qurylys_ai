"""Money/quantity column roles re-assigned when the rows prove another assignment."""

from __future__ import annotations

from qurylys.document_processing.tables.extract import Cell, TableRow, _arithmetic_roles


def _rows(data: list[list[str]]) -> list[TableRow]:
    return [TableRow(1, tuple(Cell(t, None) for t in r), (0.0, 0.0, 1.0, 1.0)) for r in data]


DATA = [
    ["1", "Работа", "м3", "14", "779", "10 906"],
    ["2", "Работа", "шт", "0,056", "5671", "318"],
    ["3", "Работа", "м2", "19,08", "1958", "37 359"],
    ["4", "Работа", "шт", "17", "8427", "143 259"],
    ["5", "Работа", "м2", "45,61", "1468", "66 955"],
    ["6", "Работа", "м2", "285", "409", "116 565"],
]
RIGHT = {0: "row_no", 1: "description", 2: "unit", 3: "quantity", 4: "unit_price", 5: "line_total"}


def test_per_unit_column_read_as_total_is_corrected_by_the_rows() -> None:
    # glued captions: column 4 got line_total, column 5 no role
    wrong = {0: "row_no", 1: "description", 2: "unit", 3: "quantity", 4: "line_total"}
    assert _arithmetic_roles(wrong, _rows(DATA)) == RIGHT


def test_a_header_the_rows_agree_with_is_kept() -> None:
    assert _arithmetic_roles(RIGHT, _rows(DATA)) is None


def test_too_few_rows_or_no_reconciling_triple_keeps_the_header() -> None:
    wrong = {0: "row_no", 1: "description", 2: "unit", 3: "quantity", 4: "line_total"}
    assert _arithmetic_roles(wrong, _rows(DATA[:3])) is None
    noise = [["1", "A", "м", "3", "7", "100"]] * 6
    assert _arithmetic_roles(wrong, _rows(noise)) is None


def test_code_row_number_and_unit_columns_are_never_reassigned() -> None:
    got = _arithmetic_roles(
        {0: "row_no", 1: "description", 2: "unit", 3: "quantity", 4: "line_total"}, _rows(DATA)
    )
    assert got is not None and got[0] == "row_no" and got[2] == "unit"


def test_gapped_column_number_row_is_not_an_item() -> None:
    from test_cost_components import _lines

    got = _lines(
        [
            ["1", "3 4 5 6", "7", "8", "9", "11"],
            ["125", "Агрегаты сварочные", "маш.-ч", "2", "100", "200"],
        ]
    )
    assert [g.item_code for g in got if g.row_kind == "item"] == ["125"]
