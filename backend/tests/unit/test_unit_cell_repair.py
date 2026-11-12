"""Centre-aligned unit cells with a description word spilled in front (real АВС estimate)."""

from __future__ import annotations

from qurylys.document_processing.tables.extract import Word, _repair_unit_columns

ROLES = {0: "description", 1: "unit", 2: "quantity"}
EDGE = 543.55  # left edge of the unit column measured on clean unit cells


def _w(text: str, x0: float, x1: float) -> Word:
    return Word(text, (x0, 66.5, x1, 76.8))


def _repair(desc: list[Word], unit: list[Word]) -> tuple[str, str]:
    cols = [desc, unit, [_w("22,5", 641, 657)]]
    _repair_unit_columns([(cols, (0.0, 66.5, 800.0, 76.8))], ROLES, EDGE)
    return " ".join(w.text for w in cols[0]), " ".join(w.text for w in cols[1])


def test_long_centred_unit_keeps_its_unit_word_when_a_description_word_spills_in() -> None:
    # "группа" belongs to the description; "м3 грунта" is centred and starts left of the edge
    desc = [_w("Разработка", 204, 250), _w("м,", 474, 482)]
    unit = [_w("группа", 485, 515), _w("м3", 535.75, 545.05), _w("грунта", 547.4, 575.8)]
    assert _repair(desc, unit) == ("Разработка м, группа", "м3 грунта")


def test_description_words_left_of_the_edge_still_move_out() -> None:
    desc = [_w("Кладка", 204, 240)]
    unit = [_w("кирпича", 505, 540), _w("м3", 546, 556)]
    assert _repair(desc, unit) == ("Кладка кирпича", "м3")


# A wide centred unit cell starting left of the unit band: its first word fell into the
# description cell (real НЦС estimate: "т конструкций" at x 525-587, band from ~531).
def test_unit_head_split_into_the_description_moves_back() -> None:
    desc = [_w("Монтаж", 204, 240), _w("направляющей", 270, 335), _w("т", 525, 530)]
    unit = [_w("конструкций", 532, 587)]
    assert _repair(desc, unit) == ("Монтаж направляющей", "т конструкций")


def test_alternative_counted_objects_move_back_together() -> None:
    desc = [_w("Установка", 204, 250), _w("задвижка", 493, 536)]
    unit = [_w("или", 539, 555), _w("клапан", 557, 590)]
    assert _repair(desc, unit) == ("Установка", "задвижка или клапан")


def test_a_distant_description_word_is_not_pulled_into_the_unit() -> None:
    # same text, but a real column gap between the two cells: nothing moves
    desc = [_w("Монтаж", 204, 240), _w("т", 500, 505)]
    unit = [_w("конструкций", 532, 587)]
    assert _repair(desc, unit) == ("Монтаж т", "конструкций")


def test_a_unit_that_already_reads_is_left_alone() -> None:
    desc = [_w("Кладка", 204, 240), _w("т", 525, 530)]
    unit = [_w("м3", 546, 556)]
    assert _repair(desc, unit) == ("Кладка т", "м3")


def test_a_preposition_in_the_unit_cell_does_not_pull_a_letter_in() -> None:
    # "... +225 °С, Т до 150 °С": "Т" is a temperature, "до" starts the next phrase
    desc = [_w("пара,", 204, 230), _w("Т", 525, 530)]
    unit = [_w("до", 532, 540)]
    assert _repair(desc, unit) == ("пара, Т", "до")
