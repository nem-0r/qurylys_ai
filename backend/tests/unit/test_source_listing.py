"""АВС source-data printouts ("ИСХОДНЫЕ ДАННЫЕ") are not BoQ tables (real corpus: 453 pages)."""

from __future__ import annotations

from qurylys.document_processing.tables.extract import is_source_listing

# Two-column plain-text printout (АВС 2021); quantities are formulas, there are no prices.
LISTING_2021 = """Программный комплекс АВС (редакция 2021.3.1)                    4
   150 Е11-070501-0102(РС295547)'8''Блоки стен подвалов массо
       й до 1 т. Установка'шт. сборных конструкций*
   151 Е11-070501-0101(РС295547)'2''Блоки стен подвалов массо
       й до 0,5 т. Установка'шт. сборных конструкций*
   152 С1221-102-0101'0,265.8+0,127.2=Ф2''Блок для стен подва
       лов класса В7,5 ФБС-Т ГОСТ 13579-78'м3*
   153 Х(1,2+0,4).0,6.2=Ф202*
   156 Е11-080101-0307'Ф202.8+Ф204.2''Стены, фундаменты'м2 поверхности*
   157 Е11-070101-0115(РС295547)'2''Балки фундаментные длиной
       до 6 м. Укладка'шт. сборных конструкций*
   161 С1225-101-0101'4''Кольцо колодцев ГОСТ 8020-2016 марки
       КС 7-3'шт.*
   162 С1225-101-0201'2''Кольцо опорное ГОСТ 8020-2016 марки
       КО 6'шт.*
"""

# The same records in a ruled "№ | Строка данных АВС" table (АВС 2024+).
LISTING_2024 = "\n".join(
    [
        "ИСХОДНЫЕ ДАННЫЕ : Э100",
        "№",
        "Строка данных АВС",
        "1",
        "Э100'Q9Ж5'ИЦ8Н2ХМШ1В1+РБДП''1'''''*",
        "2",
        "Ю''Подготовительные работы''",
        "3",
        "'в текущих ценах июль 2024г.*",
        *[f"{i}\nЕ11-0101{i:02d}-0102'{i},5''Разработка грунта'м3 грунта*" for i in range(4, 12)],
    ]
)

# A priced BoQ page: apostrophes appear only inside descriptions, never as record separators.
BOQ_PAGE = """133 234-201-0103 Мат минераловатный базальтовый прошивной м3 7,30296 25 601 186 963
134 6111-0101-1102 Изоляция матами минераловатными м3 9,058 145 597 1 318 818
136 6106-0307-0201 Монтаж опоры неподвижной 1020 т конструкций 1,45 505 947 733 623
137 222-519-0202 Опоры неподвижные 'тип А' т 1,45 1 126 260 1 633 077
"""


def test_plain_text_listing_is_detected() -> None:
    assert is_source_listing(LISTING_2021)


def test_ruled_listing_is_detected() -> None:
    assert is_source_listing(LISTING_2024)


def test_priced_boq_page_is_not_a_listing() -> None:
    assert not is_source_listing(BOQ_PAGE)
    assert not is_source_listing(BOQ_PAGE * 5)
