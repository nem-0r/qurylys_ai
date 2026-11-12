"""Count units of the normative base ("1 задвижка", "опора") read as pieces, with a flag."""

from __future__ import annotations

import pytest

from qurylys.document_processing.tables.units import (
    FLAG_COUNTED,
    is_exact_unit,
    normalize_unit,
    normalize_unit_ex,
)


@pytest.mark.parametrize(
    ("raw", "code"),
    [("задвижка", "шт"), ("1 задвижка", "шт"), ("Опора", "шт"), ("10 врезка", "10 шт"),
     ("колодец", "шт"), ("құдық", "шт")],
)  # fmt: skip
def test_counted_objects_are_pieces_with_a_flag(raw: str, code: str) -> None:
    assert normalize_unit_ex(raw) == (code, FLAG_COUNTED)


def test_counted_objects_are_never_guessed() -> None:
    assert normalize_unit("задвижки") is None  # a case form is not read
    assert normalize_unit("7 задвижка") is None  # 7 is no pricing base
    assert normalize_unit("грунта") is None
    assert not is_exact_unit("задвижка")  # the unit-column repair still treats it as text
    # words that often end a wrapped description are not count units
    assert normalize_unit("переход") is None
    assert normalize_unit("ввод") is None


def test_real_units_win_over_counted_objects() -> None:
    assert normalize_unit_ex("шт") == ("шт", None)
    assert normalize_unit_ex("м3 грунта")[0] == "м3"
