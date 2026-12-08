"""Normaliser 1.5.0 lexicon: spelled-out / inflected forms of the same unit, legal form and
currency map together; distinct legal forms and scaled units stay apart."""

import pytest

from qurylys.evaluation.normalize import normalize


@pytest.mark.parametrize(
    ("raw", "canon"),
    [
        ("кубический метр", "m3"),
        ("кубических метров", "m3"),
        ("текше м.", "m3"),
        ("м/куб", "m3"),
        ("квадратный метр", "m2"),
        ("шаршы м", "m2"),
        ("м.п.", "m"),
        ("погонный метр", "m"),
        ("қума м", "m"),
        ("тонн", "t"),
        ("штука", "pcs"),
        ("штук", "pcs"),
        ("комплект", "set"),
        ("кпл", "set"),
    ],
)
def test_unit_forms(raw: str, canon: str) -> None:
    assert normalize("unit", raw) == canon


def test_scaled_units_are_not_merged_with_base_units() -> None:
    assert normalize("unit", "100 м2") not in {"m2", None}
    assert normalize("unit", "100 м3") not in {"m3", None}


@pytest.mark.parametrize(
    ("raw", "canon"),
    [
        ("«Құрылыс» жауапкершілігі шектеулі серіктестігі", "LLP|құрылыс"),
        ("КГУ «Школа №5»", "KGU|школа №5"),
        ("Коммуналдық мемлекеттік мекеме «Мектеп»", "KGU|мектеп"),
        ("КГП «Су»", "KGP|су"),
        ("КМҚК «Балабақша»", "KGKP|балабақша"),
        ("РГКП «Институт»", "RGKP|институт"),
        ("НАО «Университет»", "NJSC|университет"),
        ("КЕАҚ «Университет»", "NJSC|университет"),
    ],
)
def test_legal_forms(raw: str, canon: str) -> None:
    assert normalize("customer", raw) == canon


def test_distinct_state_forms_are_not_merged() -> None:
    assert normalize("customer", "ГУ «Аким»") != normalize("customer", "КГУ «Аким»")
    assert normalize("customer", "ГКП «Су»") != normalize("customer", "КГП «Су»")


@pytest.mark.parametrize("raw", ["долл.", "доллар США", "долларов США", "USD"])
def test_currency_usd(raw: str) -> None:
    assert normalize("currency", raw) == "USD"
