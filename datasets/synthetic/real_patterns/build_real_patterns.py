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
        ["3", "", "Вывоз мусора", "т", "12,5", "1 000,00", "12 500,00"],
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
        ["1", "РР-1", "Монтаж панелей", "м2", "10,5", "1 000,00", "10 500,00"],
        ["2", "РР-2", "Покраска", "м2", "20", "250,00", "5 000,00"],
    ]
    for k, r in enumerate(data):
        for i, t in enumerate(r):
            cell(i, 3 + k, t)
    doc.subset_fonts()
    doc.save(OUT / "rp_ruled_two_row_header.pdf", garbage=4, deflate=True)


def main() -> None:
    for fn in (
        multiline_header_item_table,
        group_header_item_table,
        summary_table,
        resource_table,
        numeric_edge_table,
        prose_table,
        prose_quantity_rows,
        ruled_two_row_header,
    ):
        fn()
    print("written to", OUT, file=sys.stderr)


if __name__ == "__main__":
    main()
