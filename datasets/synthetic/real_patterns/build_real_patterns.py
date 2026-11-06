# ruff: noqa: RUF001
"""Synthetic LAYOUT patterns seen in real public estimates. All content is invented.

Run:  uv run python datasets/synthetic/real_patterns/build_real_patterns.py  (from backend/)
Each PDF is deterministic text-layer geometry; no real names, numbers or documents.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parent
FONTS = [
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]
SIZE = 8.0
LINE = 11.0
# column right edges / left edges of the 7-column estimate form
#           row_no code  descr  unit  qty   price total
LEFT = [40.0, 66.0, 140.0, 330.0, 380.0, 440.0, 500.0]
RIGHT = [62.0, 136.0, 326.0, 376.0, 436.0, 496.0, 556.0]
ALIGN = ["l", "l", "l", "l", "r", "r", "r"]


def font_path() -> str:
    for f in FONTS:
        if Path(f).is_file():
            return f
    raise SystemExit("no Cyrillic font found")


class Sheet:
    def __init__(
        self,
        left: list[float] = LEFT,
        right: list[float] = RIGHT,
        align: list[str] = ALIGN,
    ) -> None:
        self.doc = pymupdf.open()  # type: ignore[no-untyped-call]
        self.font = pymupdf.Font(fontfile=font_path())
        self.left, self.right, self.align = left, right, align
        self.y = 60.0
        self.page = self._new_page()

    def _new_page(self) -> pymupdf.Page:
        page = self.doc.new_page(width=595, height=842)
        page.insert_font(fontname="F0", fontfile=font_path())
        self.y = 60.0
        return page

    def new_page(self) -> None:
        self.page = self._new_page()

    def text(self, x: float, s: str) -> None:
        self.page.insert_text((x, self.y), s, fontname="F0", fontsize=SIZE)

    def row(self, cells: list[str], align: list[str] | None = None) -> None:
        al = align or self.align
        for i, c in enumerate(cells):
            if not c:
                continue
            w = self.font.text_length(c, fontsize=SIZE)
            if al[i] == "r":
                x = self.right[i] - w
            elif al[i] == "c":
                x = (self.left[i] + self.right[i]) / 2 - w / 2
            else:
                x = self.left[i]
            self.text(x, c)
        self.y += LINE

    def numbering(self) -> None:
        self.row([str(i + 1) for i in range(len(self.left))], ["c"] * len(self.left))

    def gap(self, h: float = 14.0) -> None:
        self.y += h

    def save(self, name: str) -> None:
        self.doc.subset_fonts()
        self.doc.save(OUT / name, garbage=4, deflate=True)


def multiline_header_item_table() -> None:
    """Two-line header, row-number AND code columns, numbering row, continuation page."""
    s = Sheet()
    s.text(40, "Ведомость объемов работ (вымышленный пример)")
    s.gap(24)
    s.row(
        [
            "№",
            "Шифр",
            "Наименование работ",
            "Единица",
            "Количество",
            "Стоимость",
            "Общая",
        ],
        ["l", "l", "l", "l", "r", "r", "r"],
    )
    s.row(
        [
            "п/п",
            "норматива",
            "и затрат",
            "измерения",
            "",
            "единицы, тенге",
            "стоимость",
        ],
        ["l", "l", "l", "l", "r", "r", "r"],
    )
    s.numbering()
    rows = [
        [
            "1",
            "АБ-01-001",
            "Разработка грунта вручную",
            "м3",
            "1 250,5",
            "2 000,00",
            "2 501 000,00",
        ],
        ["2", "АБ-01-002", "Засыпка траншей", "м3", "80", "350,25", "28 020,00"],
        ["3", "", "Вывоз мусора", "т", "12,5", "1000,00", "12 500,00"],
        ["", "", "Итого по смете", "", "", "", "2 541 520,00"],
    ]
    for r in rows:
        s.row(r)
    s.new_page()
    s.row(["4", "АБ-02-001", "Планировка площадей", "м2", "300", "10,00", "3 000,00"])
    s.row(["5", "АБ-02-002", "Устройство основания", "м2", "300", "20,00", "6 000,00"])
    s.save("rp_multiline_header_item.pdf")


def group_header_item_table() -> None:
    """Group header 'Стоимость, тенге' centred over the 'на единицу' and 'всего' columns."""
    left = [40.0, 80.0, 300.0, 360.0, 430.0, 490.0]
    right = [76.0, 296.0, 356.0, 426.0, 486.0, 550.0]
    s = Sheet(left, right, ["l", "l", "l", "r", "r", "r"])
    s.gap(10)
    w = s.font.text_length("Стоимость, тенге", fontsize=SIZE)
    s.text(488 - w / 2, "Стоимость, тенге")
    s.row(
        ["№ п/п", "Наименование", "Ед. изм.", "Количество", "", ""],
        ["l", "l", "l", "r", "r", "r"],
    )
    s.row(["", "", "", "", "на единицу", "всего"], ["l", "l", "l", "r", "r", "r"])
    s.row([str(i + 1) for i in range(6)], ["c"] * 6)
    s.row(
        [
            "1",
            "Монтаж перегородок из гипсокартона в два слоя",
            "м2",
            "45",
            "1 500,00",
            "67 500,00",
        ]
    )
    s.row(
        [
            "2",
            "Отделка стен декоративной штукатуркой",
            "м2",
            "120,5",
            "800,00",
            "96 400,00",
        ]
    )
    s.row(
        [
            "3",
            "Установка внутренних дверных блоков",
            "шт",
            "8",
            "12 000,00",
            "96 000,00",
        ]
    )
    s.save("rp_group_header_estimate.pdf")


def summary_table() -> None:
    left = [40.0, 80.0, 330.0, 440.0]
    right = [76.0, 326.0, 436.0, 540.0]
    s = Sheet(left, right, ["l", "l", "r", "r"])
    s.row(
        [
            "№ п/п",
            "Наименование глав, объектов,",
            "Сметная стоимость,",
            "Общая сметная",
        ],
        ["l", "l", "r", "r"],
    )
    s.row(
        ["", "работ и затрат", "тыс. тенге", "стоимость, тыс. тенге"],
        ["l", "l", "r", "r"],
    )
    s.row(["1", "2", "3", "4"], ["c"] * 4)
    for r in (
        ["1", "Подготовка территории", "1 200,5", "1 200,5"],
        ["2", "Основные объекты", "55 000,0", "55 000,0"],
        ["3", "Благоустройство", "2 000,0", "2 000,0"],
        ["", "Итого", "58 200,5", "58 200,5"],
    ):
        s.row(r)
    s.save("rp_summary_table.pdf")


def resource_table() -> None:
    left = [40.0, 80.0, 300.0, 360.0, 440.0]
    right = [76.0, 296.0, 356.0, 436.0, 540.0]
    s = Sheet(left, right, ["l", "l", "l", "r", "r"])
    s.row(
        [
            "№ п/п",
            "Наименование ресурсов",
            "Единица",
            "Количество",
            "Стоимость единицы",
        ],
        ["l", "l", "l", "r", "r"],
    )
    s.row(["", "", "измерения", "", "тенге"], ["l", "l", "l", "r", "r"])
    s.row(["1", "2", "3", "4", "5"], ["c"] * 5)
    for r in (
        ["1", "Бетон тяжелый (вымышленный)", "м3", "12,5", "30 000,00"],
        ["2", "Арматура", "т", "1,25", "400 000,00"],
        ["3", "Кран автомобильный", "маш.-ч", "8", "9 000,00"],
        ["4", "Рабочие", "чел.-ч", "40", "1 500,00"],
    ):
        s.row(r)
    s.save("rp_resource_table.pdf")


def numeric_edge_table() -> None:
    """Out-of-range, merged-value and valid cells in one table (numbered, borderless)."""
    left = [40.0, 60.0, 104.0, 234.0, 264.0, 364.0, 414.0]
    right = [56.0, 100.0, 230.0, 260.0, 360.0, 410.0, 540.0]
    s = Sheet(left, right, ALIGN)
    s.row(
        ["№", "Шифр", "Наименование", "Ед. изм.", "Кол-во", "Цена", "Сумма"],
        ["l", "l", "l", "l", "r", "r", "r"],
    )
    s.numbering()
    s.row(["1", "ЗЗ-1", "Норма в пределах", "м3", "1 250,5", "2,00", "2 501,00"])
    s.row(
        [
            "2",
            "ЗЗ-2",
            "Слишком большое количество",
            "м3",
            "123 456 789 012 345",
            "1,00",
            "5,00",
        ]
    )
    s.row(["3", "ЗЗ-3", "Склеенные значения", "м3", "10 20", "1,00", "5,00"])
    s.row(
        [
            "4",
            "ЗЗ-4",
            "Огромная сумма",
            "м3",
            "2",
            "1,00",
            "123 456 789 012 345 678 901",
        ]
    )
    s.row(["5", "ЗЗ-5", "Много знаков", "м3", "0,1234567", "10,00", "1,23"])
    s.row(["6", "ЗЗ-6", "Последняя строка", "м3", "3", "4,00", "12,00"])
    s.save("rp_numeric_edge.pdf")


def prose_table() -> None:
    """Running text under header-like words: not a table, must not yield BoQ lines."""
    s = Sheet()
    s.row(
        ["№", "Шифр", "Наименование", "Единица", "Количество", "Цена", "Сумма"],
        ["l", "l", "l", "l", "l", "l", "l"],
    )
    s.numbering()
    for t in (
        "Настоящий раздел описывает общие положения",
        "организации строительства и",
        "порядок приемки выполненных работ в",
        "соответствии с проектом и нормами",
        "действующего законодательства",
    ):
        s.row(["", "", t, "", "", "", ""], ["l"] * 7)
    s.save("rp_prose_table.pdf")


def prose_quantity_rows() -> None:
    """Confident header; two rows carry prose in the quantity column and no price/total."""
    s = Sheet(
        left=[40.0, 66.0, 124.0, 224.0, 284.0, 444.0, 504.0],
        right=[62.0, 120.0, 220.0, 270.0, 440.0, 500.0, 556.0],
    )
    s.row(
        ["№", "Шифр", "Наименование", "Единица", "Количество", "Цена", "Сумма"],
        ["l", "l", "l", "l", "l", "l", "l"],
    )
    s.numbering()
    s.row(["1", "АБ-1", "Бетон М300", "м3", "10", "1000,00", "10000,00"])
    s.row(["2", "АБ-2", "Работы", "", "по условиям договора на строительство сетей", "", ""])
    s.row(["3", "АБ-3", "Арматура", "т", "2", "5000,00", "10000,00"])
    s.row(["4", "АБ-4", "Монтаж", "", "согласно перечню работ в приложении к договору", "", ""])
    s.save("rp_prose_quantity_rows.pdf")


def ruled_two_row_header() -> None:
    """Ruled grid: merged group header over two columns, numbering row, two data rows."""
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="F0", fontfile=font_path())
    xs = [40.0, 70.0, 130.0, 300.0, 350.0, 420.0, 500.0, 560.0]
    rows_y = [60.0 + 18.0 * i for i in range(7)]

    def cell(ci: int, ri: int, text: str, span: int = 1) -> None:
        r = pymupdf.Rect(xs[ci], rows_y[ri], xs[ci + span], rows_y[ri + 1])
        page.draw_rect(r, color=(0, 0, 0), width=0.7)
        page.insert_text((r.x0 + 2, r.y0 + 12), text, fontname="F0", fontsize=7)

    head = ["№ п/п", "Шифр", "Наименование", "Ед. изм.", "Количество"]
    for i, t in enumerate(head):
        cell(i, 0, t)
        cell(i, 1, "")
    cell(5, 0, "Стоимость, тенге", span=2)
    cell(5, 1, "единицы")
    cell(6, 1, "всего")
    for i in range(7):
        cell(i, 2, str(i + 1))
    data = [
        ["1", "РР-1", "Монтаж панелей", "м2", "10,5", "1000,00", "10 500,00"],
        ["2", "РР-2", "Покраска", "м2", "20", "250,00", "5 000,00"],
    ]
    for k, r in enumerate(data):
        for i, t in enumerate(r):
            cell(i, 3 + k, t)
    doc.subset_fonts()
    doc.save(OUT / "rp_ruled_two_row_header.pdf", garbage=4, deflate=True)


# --- RD4: the multi-level local estimate form (resource / index method) ------------------------
# 13 printed columns: number, code, description, unit, quantity (per unit | per project), cost per
# unit (total, machines), total cost (total, machines, materials), overheads, total with overheads.
FORM_COLS = [
    (30.0, 52.0),
    (54.0, 126.0),
    (130.0, 296.0),
    (300.0, 346.0),
    (350.0, 424.0),
    (428.0, 470.0),
    (472.0, 512.0),
    (516.0, 562.0),
    (564.0, 604.0),
    (606.0, 650.0),
    (652.0, 696.0),
    (698.0, 752.0),
]
FORM_SIZE = 7.0


class Form:
    """Landscape sheet; every text is placed by absolute x so wrapped cells and staggered
    multi-level header lines look like the printed form. All content is invented."""

    def __init__(self) -> None:
        self.doc = pymupdf.open()  # type: ignore[no-untyped-call]
        self.font = pymupdf.Font(fontfile=font_path())
        self.y = 40.0
        self.page = self._new_page()

    def _new_page(self) -> pymupdf.Page:
        page = self.doc.new_page(width=842, height=595)
        page.insert_font(fontname="F0", fontfile=font_path())
        self.y = 40.0
        return page

    def new_page(self) -> None:
        self.page = self._new_page()

    def put(self, col: int, text: str, align: str = "l", span: int = 1) -> None:
        left, right = FORM_COLS[col][0], FORM_COLS[col + span - 1][1]
        w = self.font.text_length(text, fontsize=FORM_SIZE)
        x = {"l": left, "r": right - w, "c": (left + right) / 2 - w / 2}[align]
        self.page.insert_text((x, self.y), text, fontname="F0", fontsize=FORM_SIZE)

    def at(self, x: float, text: str) -> None:
        self.page.insert_text((x, self.y), text, fontname="F0", fontsize=FORM_SIZE)

    def line(self, pitch: float = 9.0) -> None:
        self.y += pitch

    def save(self, name: str) -> None:
        self.doc.subset_fonts()
        self.doc.save(OUT / name, garbage=4, deflate=True)


def _form_header(f: Form, lang: str) -> None:
    ru = lang == "ru"
    top = [  # (column, span, text)
        (4, 1, "Количество" if ru else "Саны"),
        (5, 2, "Стоимость единицы, тенге" if ru else "Бірлік құны, теңге"),
        (7, 3, "Общая стоимость, тенге" if ru else "Жалпы құны, теңге"),
        (10, 1, "Накладные" if ru else "Үстеме"),
        (11, 1, "Всего" if ru else "Барлығы"),
    ]
    second = [
        (0, "№" if ru else "№ р/с"),
        (1, "Шифр норм," if ru else "Нормалар шифры,"),
        (2, "Наименование работ" if ru else "Жұмыстар мен шығындардың"),
        (3, "Единица" if ru else "Өлшем"),
        (5, "Всего" if ru else "Барлығы"),
        (6, "эксплуатация" if ru else "пайдалану"),
        (7, "Всего" if ru else "Барлығы"),
        (8, "эксплуатация" if ru else "пайдалану"),
        (9, "материалы" if ru else "материалдар"),
        (10, "расходы, тенге" if ru else "шығындар, теңге"),
        (11, "стоимость с" if ru else "құны"),
    ]
    third = [
        (0, "п/п" if ru else ""),
        (1, "код ресурса" if ru else "ресурс коды"),
        (2, "и затрат" if ru else "атауы"),
        (3, "измерения" if ru else "бірлігі"),
        (5, "зарплата" if ru else "жалақы"),
        (6, "машин" if ru else "машиналар"),
        (7, "зарплата" if ru else "жалақы"),
        (8, "машин" if ru else "машиналар"),
        (9, "оборудование," if ru else "жабдық,"),
        (11, "накладными" if ru else "үстемемен"),
    ]
    for col, span, text in top:
        f.put(col, text, "c", span)
    f.line()
    for col, text in second:
        f.put(col, text, "c")
    f.at(350, "на единицу" if ru else "бірлікке")
    f.line()
    for col, text in third:
        f.put(col, text, "c")
    f.at(386, "по проекту" if ru else "жоба бойынша")
    f.line()
    f.put(5, "рабочих-" if ru else "жұмысшы-", "c")
    f.put(7, "рабочих-" if ru else "жұмысшы-", "c")
    f.put(9, "мебель" if ru else "жиһаз", "c")
    f.put(10, "Сметная" if ru else "Сметалық", "c")
    f.put(11, "расходами и" if ru else "пайдамен", "c")
    f.line()
    f.put(5, "строителей" if ru else "құрылысшы", "c")
    f.put(7, "строителей" if ru else "құрылысшы", "c")
    f.put(9, "инвентарь" if ru else "мүкәммал", "c")
    f.put(10, "прибыль" if ru else "пайда", "c")
    f.put(11, "прибылью, тенге" if ru else "теңге", "c")
    f.line(12.0)
    for i in range(12):
        f.put(i, str(i + 1), "c")
    f.line(14.0)


def _form_item(f: Form, lang: str, no: str, code: str, descr: list[str], values: list[str]) -> None:
    """Head line (number, code, description), wrapped lines, then the values line."""
    f.put(0, no, "c")
    f.put(1, code)
    f.put(2, descr[0])
    f.line()
    for extra in descr[1:]:
        f.put(2, extra)
        f.line()
    f.put(1, "РСНБ РК 2022" if lang == "ru" else "ҚР ЕНБ 2022")
    f.line()
    unit, qty, price, price_m, total, total_m, mat, over, grand = values
    f.put(1, "Кзтр и Кэм=1,06")
    f.put(3, unit)
    f.put(4, qty, "r")
    for col, v in zip(
        range(5, 12), (price, price_m, total, total_m, mat, over, grand), strict=True
    ):
        f.put(col, v, "r")
    f.line()
    f.put(2, "НР - 94%; СП - 8%" if lang == "ru" else "ҮШ - 94%; СП - 8%")
    f.put(5, price, "r")
    f.put(7, total, "r")
    f.line(12.0)


def local_estimate_form(lang: str) -> None:
    """Three-level header (group captions over per-unit and total cost columns), column-number
    row, a coefficient note across the table, section heading, wrapped items (number + code +
    description lines, values on a later line), an overhead sub-row, a priced resource item,
    a section subtotal and a second page with a repeated stamp and number row."""
    ru = lang == "ru"
    f = Form()
    f.at(40, "Локальная смета (вымышленный пример)" if ru else "Жергілікті смета (ойдан құралған)")
    f.line(14.0)
    f.at(
        40,
        "Составлена в текущих ценах 1 квартала 2022 года"
        if ru
        else "2022 жылғы 1 тоқсан бағасымен",
    )
    f.line(11.0)
    f.at(560, "Сметная стоимость" if ru else "Сметалық құны")
    f.at(700, "2603,430 тыс.тенге" if ru else "2603,430 мың теңге")
    f.line(16.0)
    _form_header(f, lang)
    note = (
        "Коэффициент 1,55 к нормам затрат труда, времени эксплуатации машин для работ в стесненных "
        "условиях (вымышленное примечание к форме). Применяется к строкам ниже."
        if ru
        else "Тар жағдайдағы жұмыстар үшін еңбек шығынының нормасына 1,55 коэффициент (ойдан "
        "құралған ескерту). Төмендегі жолдарға қолданылады."
    )
    f.at(30, note[:110])
    f.line()
    f.at(30, note[110:])
    f.line(12.0)
    f.at(
        300,
        "РАЗДЕЛ 1. Помещение 101 (вымышленное)" if ru else "1-бөлім. 101-бөлме (ойдан құралған)",
    )
    f.line(12.0)
    _form_item(
        f, lang, "1", "Е99-000101-0001",
        ["Устройство покрытия из плиток", "на клее из сухих смесей"] if ru
        else ["Тақтайшадан жабын төсеу", "құрғақ қоспа желіміне"],
        ["м2 покрытия", "5,1", "3849,88", "41,76", "19634,39", "213", "275", "18085", "40736"],
    )  # fmt: skip
    f.put(0, "2", "c")
    f.put(1, "Стоимость" if ru else "Құны")
    f.put(2, "Плитка керамическая" if ru else "Керамикалық тақтайша")
    f.line()
    f.put(1, "СТ-ПЛИТКА")
    f.line()
    f.put(3, "м2")
    f.put(4, "5,202", "r")
    f.put(5, "3125,00", "r")
    f.put(7, "16256,25", "r")
    f.put(9, "16256", "r")
    f.put(11, "17557", "r")
    f.line()
    f.put(2, "СП - 8%")
    f.put(5, "--", "r")
    f.put(7, "--", "r")
    f.line(12.0)
    _form_item(
        f, lang, "3", "Е99-000202-0002",
        ["Грунтовка поверхностей" if ru else "Беттерді грунттау"],
        ["м2", "26", "150,09", "4,75", "3902,34", "123", "--", "2619", "7042"],
    )  # fmt: skip
    f.put(2, "ИТОГО ПО РАЗДЕЛУ 1" if ru else "Жиыны: 1-бөлім бойынша")
    f.put(7, "39792,98", "r")
    f.line()
    f.new_page()
    f.at(40, "Программный комплекс (вымышленный)")
    f.at(780, "2")
    f.line(10.0)
    for i in range(12):
        f.put(i, str(i + 1), "c")
    f.line(14.0)
    _form_item(
        f, lang, "4", "Е99-000303-0003",
        ["Разборка перегородок" if ru else "Бөлгіштерді бұзу"],
        ["м2", "12,5", "220,00", "--", "2750,00", "--", "--", "2750", "3000"],
    )  # fmt: skip
    f.put(0, "4.1", "c")
    f.put(1, "1")
    f.put(2, "Затраты труда рабочих" if ru else "Жұмысшылар еңбегі")
    f.put(3, "чел-ч")
    f.put(4, "0,25  3,125", "r")
    f.put(5, "880,00", "r")
    f.put(7, "2750,00", "r")
    f.line(12.0)
    _form_item(
        f, lang, "5", "Е99-000404-0004",
        ["Устройство основания" if ru else "Негіз құрылғысы"],
        ["м3", "3,2", "1000,00", "--", "3200,00", "--", "--", "3200", "3500"],
    )  # fmt: skip
    _form_item(
        f, lang, "6", "Е99-000505-0005",
        ["Окраска стен" if ru else "Қабырғаларды бояу"],
        ["м2", "40", "310,00", "--", "12400,00", "--", "--", "12400", "13500"],
    )  # fmt: skip
    f.save("rp_local_estimate_form.pdf" if ru else "rp_local_estimate_form_kk.pdf")


# --- RD4: cost summaries (сводный сметный расчет / объектная смета) ----------------------------


def cost_summary(lang: str) -> None:
    """Chapters, objects, wrapped names, three cost columns (construction / equipment / other) and
    a total column in thousand tenge; the chapter total rows and the grand total."""
    ru = lang == "ru"
    left = [40.0, 80.0, 360.0, 420.0, 480.0, 540.0]
    right = [76.0, 356.0, 416.0, 476.0, 536.0, 596.0]
    s = Sheet(left, right, ["l", "l", "r", "r", "r", "r"])
    s.row(
        [
            "№ п/п" if ru else "№ р/с",
            "Наименование глав, объектов," if ru else "Тараулардың, объектілердің,",
            "строительных" if ru else "құрылыс",
            "оборудования," if ru else "жабдық,",
            "прочих" if ru else "өзге",
            "Всего" if ru else "Барлығы құны,",
        ],
        ["l", "l", "r", "r", "r", "r"],
    )
    s.row(
        [
            "",
            "работ и затрат" if ru else "жұмыстар мен шығындардың атауы",
            "работ" if ru else "жұмыстар",
            "мебели" if ru else "жиһаз",
            "затрат" if ru else "шығындар",
            "стоимость, тыс. тенге" if ru else "мың теңге",
        ],
        ["l", "l", "r", "r", "r", "r"],
    )
    s.row([str(i + 1) for i in range(6)], ["c"] * 6)
    rows = [
        ["", "Глава 1. Подготовка территории" if ru else "1-тарау. Аумақты дайындау", "", "", "", ""],
        ["1", "Подготовительные работы" if ru else "Дайындық жұмыстары", "5 043,897", "--", "--", "5 043,897"],
        ["", "Итого по главе 1" if ru else "1-тарау бойынша жиыны", "5 043,897", "--", "--", "5 043,897"],
        ["", "Глава 2. Основные объекты" if ru else "2-тарау. Негізгі объектілер", "", "", "", ""],
        [
            "2",
            "Строительство здания" if ru else "Ғимарат құрылысы",
            "3 809 682,110",
            "478 454,794",
            "--",
            "4 288 136,904",
        ],
        ["", "Итого по главе 2" if ru else "2-тарау бойынша жиыны", "3 809 682,110", "478 454,794", "--", "4 288 136,904"],
        ["", "ИТОГО ПО ГЛАВАМ 1-2" if ru else "1-2 ТАРАУЛАР БОЙЫНША ЖИЫНЫ", "3 814 726,007", "478 454,794", "--", "4 293 180,801"],
    ]  # fmt: skip
    for r in rows:
        s.row(r)
    s.save("rp_cost_summary.pdf" if ru else "rp_cost_summary_kk.pdf")


# --- RD5: unit-column overflow, signature blocks, thousand-scale totals --------------------------

R5_LEFT = [40.0, 66.0, 140.0, 360.0, 420.0, 470.0, 520.0]
R5_RIGHT = [62.0, 136.0, 340.0, 400.0, 466.0, 516.0, 566.0]
R5_ALIGN = ["l", "l", "l", "l", "r", "r", "r"]


def _r5_sheet(total_caption: str = "") -> Sheet:
    """Seven-column borderless estimate with a header, a numbering row and a wide unit gap."""
    s = Sheet(R5_LEFT, R5_RIGHT, R5_ALIGN)
    s.text(40, "Ведомость (вымышленный пример)")
    s.gap(22)
    s.row(
        ["№", "Шифр", "Наименование работ", "Единица", "Количество", "Цена", "Стоимость"],
        ["l", "l", "l", "l", "r", "r", "r"],
    )
    if total_caption:
        s.row(["", "", "", "", "", "", total_caption], ["l", "l", "l", "l", "r", "r", "r"])
    s.numbering()
    return s


def _r5_item(
    s: Sheet,
    no: str,
    code: str,
    descr: str,
    unit: str,
    values: tuple[str, str, str],
    *,
    spill: str = "",
    spill_x: float = 0.0,
    unit_x: float = 360.0,
) -> None:
    """One printed line. ``spill`` is the tail of a wrapped description that runs past the
    description column; it is printed at ``spill_x`` (inside the unit column band)."""
    s.text(40, no)
    s.text(66, code)
    s.text(140, descr)
    if spill:
        s.text(spill_x, spill)
    if unit:
        s.text(unit_x, unit)
    for v, right in zip(values, (466.0, 516.0, 566.0), strict=True):
        s.text(right - s.font.text_length(v, fontsize=SIZE), v)
    s.y += LINE


def unit_overflow_table() -> None:
    """Borderless table whose wrapped descriptions straddle the unit column boundary: tail words
    ("РК", "с") sit left of the unit column, others ("мм") touch it; the unit follows."""
    s = _r5_sheet()
    q = ("0,5", "1000,00", "500,00")
    _r5_item(s, "1", "АБ-01-001", "Арматура периодического профиля класса А-III СТ", "т", q,
             spill="РК", spill_x=346.0)  # fmt: skip
    _r5_item(s, "2", "АБ-01-002", "Электроды марки УОНИ-13/45 диаметром 4", "кг", q,
             spill="мм", spill_x=348.0, unit_x=366.0)  # fmt: skip
    _r5_item(s, "3", "АБ-01-003", "Разработка грунта вручную глубиной до 2 м без креплений", "м3",
             q, spill="с", spill_x=346.0)  # fmt: skip
    _r5_item(s, "4", "АБ-01-004", "Засыпка траншей", "м3", ("10", "100,00", "1000,00"))
    _r5_item(s, "5", "АБ-01-005", "Устройство основания", "100 м2", ("2", "50,00", "100,00"))
    _r5_item(s, "6", "АБ-01-006", "Планировка площади", "м3 грунта", ("3", "10,00", "30,00"))
    _r5_item(s, "7", "АБ-01-007", "Монтаж трубы", "м3, маш.-ч", ("4", "10,00", "40,00"))
    _r5_item(s, "8", "АБ-01-008", "Бетон тяжелый класса В25", "м3", ("6", "20,00", "120,00"))
    s.new_page()
    _r5_item(s, "9", "АБ-02-001", "Сталь листовая марки БНД", "т", q, spill="СТ", spill_x=346.0)
    _r5_item(s, "10", "АБ-02-002", "Прокладка кабеля", "м", ("5", "10,00", "50,00"))
    s.save("rp_unit_overflow.pdf")


def signature_block_table() -> None:
    """Item rows followed by the approval and signature block printed in the table columns."""
    s = _r5_sheet()
    for n, (code, descr, unit) in enumerate(
        [
            ("АБ-03-001", "Разборка перегородок", "м2"),
            ("АБ-03-002", "Устройство основания", "м3"),
            ("АБ-03-003", "Проверка герметичности швов", "м"),
        ],
        start=1,
    ):
        _r5_item(s, str(n), code, descr, unit, ("2", "100,00", "200,00"))
    s.row(["", "", "Итого по смете", "", "", "", "600,00"])
    s.row(["", "", "Составил", "", "", "", ""])
    s.row(["", "", "Проверил", "", "", "", ""])
    s.row(["", "", "Главный инженер проекта", "", "", "", ""])
    s.row(["", "", "Фамилия И.О.", "", "", "", ""])
    s.row(["", "", "Утверждаю", "М.П.", "", "", ""])
    s.row(["", "", "Жасаған", "", "", "", ""])
    s.row(["", "", "Тексерген", "Сидоров П.Р.", "", "", ""])
    s.save("rp_signature_block.pdf")


def thousand_scale_tables() -> None:
    """Totals printed in thousands of tenge (total = quantity x price / 1000). Evidence is in the
    header, in a unit note above the table, or only in a stamp sentence (no evidence for lines)."""
    rows = [
        ("1", "АБ-04-001", "Разработка грунта", "м3", ("10", "5000,00", "50,000")),
        ("2", "АБ-04-002", "Засыпка траншей", "м3", ("20", "1500,00", "30,000")),
    ]
    s = _r5_sheet("тыс. тенге")
    for r in rows:
        _r5_item(s, *r)
    s.save("rp_thousand_header.pdf")

    s = Sheet(R5_LEFT, R5_RIGHT, R5_ALIGN)
    s.text(40, "Ведомость (вымышленный пример)")
    s.gap(10)
    s.text(40, "(в тыс. тенге)")
    s.gap(40)
    s.row(
        ["№", "Шифр", "Наименование работ", "Единица", "Количество", "Цена", "Стоимость"],
        ["l", "l", "l", "l", "r", "r", "r"],
    )
    s.numbering()
    for r in rows:
        _r5_item(s, *r)
    s.save("rp_thousand_page_note.pdf")

    s = Sheet(R5_LEFT, R5_RIGHT, R5_ALIGN)
    s.text(40, "Ведомость (вымышленный пример)")
    s.gap(10)
    s.text(40, "Сметная стоимость 721,017 тыс. тенге, в том числе возвратных сумм нет")
    s.gap(40)
    s.row(
        ["№", "Шифр", "Наименование работ", "Единица", "Количество", "Цена", "Стоимость"],
        ["l", "l", "l", "l", "r", "r", "r"],
    )
    s.numbering()
    for r in rows:
        _r5_item(s, *r)
    s.save("rp_thousand_stamp_only.pdf")


def main() -> None:
    """Regenerate every fixture, or only a named group: ``... build_real_patterns.py rd4`` or ``rd5``."""
    old = (
        multiline_header_item_table,
        group_header_item_table,
        summary_table,
        resource_table,
        numeric_edge_table,
        prose_table,
        prose_quantity_rows,
        ruled_two_row_header,
    )
    rd4 = (
        lambda: local_estimate_form("ru"),
        lambda: local_estimate_form("kk"),
        lambda: cost_summary("ru"),
        lambda: cost_summary("kk"),
    )
    rd5 = (unit_overflow_table, signature_block_table, thousand_scale_tables)
    if sys.argv[1:] == ["rd5"]:
        selected = rd5
    elif sys.argv[1:] == ["rd4"]:
        selected = rd4
    else:
        selected = (*old, *rd4, *rd5)
    for fn in selected:
        fn()
    print("written to", OUT, file=sys.stderr)


if __name__ == "__main__":
    main()
