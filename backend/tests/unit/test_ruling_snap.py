"""Borderless column cuts snap onto printed cell borders (stroked or thin filled bars)."""

from __future__ import annotations

import pymupdf
import pytest

from qurylys.document_processing.tables.extract import (
    BBox,
    Word,
    _snap_to_rulings,
    _vertical_rulings,
)


def _w(text: str, x0: float, x1: float, y: float) -> Word:
    box: BBox = (x0, y, x1, y + 8.0)
    return Word(text, box)


CENTRES = [100.0, 300.0, 500.0]
BANDS = ((float("-inf"), 200.0), (200.0, 470.0), (470.0, float("inf")))
DATA = [[_w("x", 90.0, 110.0, 100.0 + 12.0 * i)] for i in range(10)]


def test_cut_moves_onto_the_border_between_the_column_numbers() -> None:
    borders = [(453.0, 95.0, 220.0), (200.5, 95.0, 220.0)]
    bands = _snap_to_rulings(BANDS, CENTRES, borders, DATA)
    assert bands[1] == (200.5, 453.0)


def test_short_or_outside_borders_change_nothing() -> None:
    short = [(453.0, 100.0, 110.0)]  # an underline-sized tick, not a cell border
    assert _snap_to_rulings(BANDS, CENTRES, short, DATA) == BANDS
    outside = [(600.0, 95.0, 220.0)]  # beyond the last column centre
    assert _snap_to_rulings(BANDS, CENTRES, outside, DATA) == BANDS
    assert _snap_to_rulings(BANDS, CENTRES, [], DATA) == BANDS


def test_nearest_border_wins_when_two_lie_between_centres() -> None:
    borders = [(420.0, 95.0, 220.0), (480.0, 95.0, 220.0)]
    assert _snap_to_rulings(BANDS, CENTRES, borders, DATA)[1][1] == pytest.approx(480.0)


def test_filled_bars_and_stroked_lines_are_both_borders() -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=400)
    page.draw_rect(pymupdf.Rect(200, 50, 200.6, 300), color=None, fill=(0, 0, 0))  # filled bar
    page.draw_line(pymupdf.Point(450, 50), pymupdf.Point(450, 300))  # stroked line
    page.draw_rect(pymupdf.Rect(50, 50, 550, 50.6), color=None, fill=(0, 0, 0))  # horizontal
    page.draw_rect(pymupdf.Rect(300, 100, 340, 140), color=None, fill=(0.5, 0.5, 0.5))  # shading
    xs = sorted(round(x) for x, _y0, _y1 in _vertical_rulings(page))
    assert xs == [200, 450]
