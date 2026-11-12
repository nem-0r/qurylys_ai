"""A carried borderless table stops where the page prints another table's column-number row."""

from __future__ import annotations

from qurylys.document_processing.tables.extract import (
    MODE_BORDERLESS,
    Carry,
    Word,
    _numbering_width,
    _starts_other_table,
)


def _line(tokens: list[str], y: float = 100.0) -> list[Word]:
    return [Word(t, (50.0 + 30 * i, y, 60.0 + 30 * i, y + 8)) for i, t in enumerate(tokens)]


def _carry(width: int) -> Carry:
    bands = tuple((50.0 + 30 * i, 75.0 + 30 * i) for i in range(width))
    return Carry(MODE_BORDERLESS, {0: "row_no", 1: "description"}, width, bands)


def test_numbering_width_tolerates_merged_columns() -> None:
    assert _numbering_width(["1", "2", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13"]) == 12
    assert _numbering_width(["1", "2", "3", "4", "5", "6"]) == 6
    assert _numbering_width(["1", "2", "3"]) is None  # too short
    assert _numbering_width(["1", "2", "9", "10", "11"]) is None  # gap of 7: data
    assert _numbering_width(["3", "4", "5", "6", "7"]) is None  # does not start at 1 or 2


def test_a_wider_numbering_row_starts_another_table() -> None:
    title = _line(["Ведомость", "снятия", "ПРС"], 60)
    numbering = _line(["1", "2", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13"])
    assert _starts_other_table([title, numbering], _carry(6))


def test_the_same_numbering_row_continues_the_table() -> None:
    assert not _starts_other_table([_line(["1", "2", "3", "4", "5", "6"])], _carry(6))


def test_a_page_without_numbering_continues_the_table() -> None:
    assert not _starts_other_table([_line(["Монтаж", "опоры", "т", "1,45"])], _carry(6))
