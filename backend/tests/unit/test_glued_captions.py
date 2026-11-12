"""Neighbouring column captions printed without a gap (real АВС local estimate, page 6)."""

from __future__ import annotations

from qurylys.document_processing.tables.extract import Word, _glued_captions, _numbered_table

BANDS = ((float("-inf"), 600.0), (600.0, 690.0), (690.0, float("inf")))


def _w(text: str, x0: float, y0: float = 260.0, width: float | None = None) -> Word:
    return Word(text, (x0, y0, x0 + (width or 6.0 * len(text)), y0 + 9.0))


def test_two_captions_without_a_gap_are_split_by_column() -> None:
    ph = [
        _w("Стоимость", 610),
        _w("единицы", 660, width=26),
        _w("Общая", 700),
        _w("стоимость,", 738),
    ]
    got = _glued_captions(ph, BANDS)
    assert got is not None
    assert [w.text for w in got[1]] == ["Стоимость", "единицы"]
    assert [w.text for w in got[2]] == ["Общая", "стоимость,"]


def test_a_group_header_over_two_columns_stays_shared() -> None:
    ph = [_w("Сметная", 640), _w("стоимость,", 700), _w("тенге", 760)]
    assert _glued_captions(ph, BANDS) is None
    assert _glued_captions([_w("Стоимость", 610)], BANDS) is None


def test_numbered_table_maps_per_unit_and_total_columns() -> None:
    y = 260.0
    head = [
        _w("Наименование", 100, y), _w("Единица", 330, y), _w("Количество", 420, y),
        _w("Стоимость", 520, y, 48), _w("единицы", 570, y, 30),
        _w("Общая", 602, y, 26), _w("стоимость,", 630, y, 40),
    ]  # fmt: skip
    nums = [_w(str(i + 1), x, y + 20, 5) for i, x in enumerate((130, 345, 445, 560, 640))]
    rows = [
        [_w("Разборка", 100, y + 35 + 12 * k), _w("м2", 340, y + 35 + 12 * k, 10),
         _w(q, 445, y + 35 + 12 * k, 20), _w(p, 555, y + 35 + 12 * k, 20),
         _w(t, 640, y + 35 + 12 * k, 30)]
        for k, (q, p, t) in enumerate((("14", "779", "10,906"), ("285", "409", "116,565")))
    ]  # fmt: skip
    t = _numbered_table([head, nums, *rows], 6, None)
    assert t is not None
    assert sorted(t.roles.values()) == [
        "description", "line_total", "quantity", "unit", "unit_price",
    ]  # fmt: skip
