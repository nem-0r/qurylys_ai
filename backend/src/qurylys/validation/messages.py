"""Explanation templates (RU). Findings state facts; they never speak of intent.

``PROHIBITED_STEMS`` is checked by a unit test over every template (AC-05.4)."""

# ruff: noqa: RUF001
from __future__ import annotations

PROHIBITED_STEMS = (
    "мошенн", "фальсиф", "манипул", "подлог", "умысел", "умышлен", "обман", "хищен", "махинац",
    "подделк", "fraud", "forg", "falsif", "manipul",
)  # fmt: skip

LEGIT_CAUSES = (
    "различия в трактовке НДС, различия в объёме работ, резервы на непредвиденные затраты, "
    "авансовые платежи, округление"
)

TEMPLATES: dict[str, str] = {
    "boq.line_arithmetic": (
        "Позиция {code} (строка {row}): {quantity} × {unit_price} = {computed}; "
        "в документе указано {stated}; разница {difference} (допуск {tolerance}: {basis})."
    ),
    "boq.line_arithmetic_thousand": (
        "Позиция {code} (строка {row}): {quantity} × {unit_price} = {computed}; "
        "в документе указано {stated}; разница {difference} (допуск {tolerance}: {basis}). "
        "Строка помечена единицей стоимости «тыс. тенге», и расхождение исчезает при сравнении "
        "с поправкой в 1000 раз. Значения не изменены; требуется проверка единицы стоимости."
    ),
    "boq.missing_value": (
        "Позиция {code} (строка {row}): не извлечены обязательные значения: {fields}. "
        "Арифметическая проверка этой строки пропущена."
    ),
    "boq.missing_column": (
        "В таблицах ведомости нет колонок: {fields} (строк: {count}); эти значения не "
        "проверялись. Если колонка в документе есть, её заголовок не распознан."
    ),
    "boq.unparseable_number": (
        "Позиция {code} (строка {row}): значение «{raw}» поля «{field}» не распознано как число. "
        "Арифметическая проверка этой строки пропущена."
    ),
    "boq.number_ambiguous": (
        "Позиция {code} (строка {row}): значение «{raw}» поля «{field}» допускает два прочтения "
        "(разделитель групп разрядов или десятичный знак); принято десятичное. Требуется проверка."
    ),
    "boq.nonpositive": (
        "Позиция {code} (строка {row}): поле «{field}» имеет значение {value}; ожидается "
        "положительное число."
    ),
    "boq.unknown_unit": (
        "Позиция {code} (строка {row}): единица измерения «{unit}» отсутствует в справочнике "
        "единиц."
    ),
    "boq.duplicate_code": (
        "Позиция {code} с тем же наименованием, объёмом и стоимостью повторяется в том же "
        "разделе (строки {rows}); проверьте, не учтена ли она дважды."
    ),
    "boq.no_lines": "Отсутствуют данные: в ведомости не извлечено ни одной позиции.",
    "boq.total_missing": (
        "Итог ведомости не найден; проверка суммы позиций пропущена (сумма позиций {computed})."
    ),
    "boq.total_missing_unpriced": (
        "Итог ведомости не найден, и у позиций нет стоимостей (ведомость объёмов); "
        "проверка суммы не применяется."
    ),
    "boq.sum_skipped": (
        "Проверка суммы позиций пропущена: у позиций (строки {rows}) нет распознанной стоимости."
    ),
    "boq.sum_skipped_totals": (
        "Проверка суммы позиций пропущена: в документе несколько разных итогов "
        "(строки {rows}), общий итог не определён."
    ),
    "boq.sum_total": (
        "Сумма стоимостей позиций {computed} не совпадает с итогом ведомости {stated}; "
        "разница {difference} (допуск {tolerance})."
    ),
    "boq.subtotal": (
        "Сумма позиций раздела «{section}» {computed} не совпадает с подитогом {stated} "
        "(строка {row}); разница {difference} (допуск {tolerance})."
    ),
    "boq.vat_total": (
        "Итого {net} + НДС {vat} = {computed}; в документе «всего с НДС» {stated}; "
        "разница {difference} (допуск {tolerance})."
    ),
    "boq.vat_rate": (
        "Ставка НДС {rate}% от итога {net} даёт {computed}; в документе указан НДС {stated}; "
        "разница {difference} (допуск {tolerance})."
    ),
    "compare.consistent": (
        "Сумма договора {contract} согласуется с ведомостью в варианте: {variants}."
    ),
    "compare.review": (
        "Сумма договора {contract} не совпадает ни с одним из проверенных вариантов ведомости "
        "({variants}). Ближайший вариант «{closest}» даёт {closest_value}, разница {difference}. "
        "Возможные причины: " + LEGIT_CAUSES + ". Требуется экспертная проверка."
    ),
    "compare.rate_uncertain": (
        "Ставка НДС зависит от даты поставки ({reason}); проверены ставки {rates}. "
        "Сумма договора {contract} совпадает в вариантах: {matched}. "
        "Требуется экспертная проверка применимой ставки."
    ),
    "compare.rate_uncertain_nomatch": (
        "Ставка НДС зависит от даты поставки ({reason}); проверены ставки {rates}. "
        "Сумма договора {contract} не совпадает ни с одним вариантом ({variants}); "
        "ближайший «{closest}» даёт {closest_value}, разница {difference}. "
        "Возможные причины: " + LEGIT_CAUSES + ". Требуется экспертная проверка."
    ),
    "compare.missing": "Отсутствуют данные: {what}. Сравнение договора и ведомости пропущено.",
    "compare.selection": (
        "В проекте несколько документов типа «{kind}» ({count}); для сравнения выбран последний "
        "загруженный. Требуется подтверждение выбора."
    ),
    "contract.number_homoglyph": (
        "Номер договора «{raw}» содержит латинские буквы, похожие на кириллические. "
        "Возможное значение: «{candidate}». Исходное значение не изменено; требуется проверка."
    ),
    "contract.amount_words_mismatch": (
        "Сумма договора цифрами {digits} не совпадает с суммой прописью {words}. "
        "Значение не изменено; требуется проверка по оригиналу."
    ),
    "field.ocr_low_quality": (
        "Поле «{field}» прочитано со страницы {page} с низким качеством распознавания "
        "скана; значение нужно проверить по оригиналу."
    ),
    "field.fuzzy_match": (
        "Поле «{field}» найдено с учётом ошибок распознавания (нечёткое совпадение "
        "ключевых слов); значение взято из оригинального текста без изменений."
    ),
    "rule_error": (
        "Проверка группы «{group}» завершилась ошибкой ({error}); результаты этой группы неполны."
    ),
}


# Russian labels of extracted fields for explanations (identifiers stay in ``details``).
FIELD_LABELS_RU: dict[str, str] = {
    "contract_number": "Номер договора",
    "contract_date": "Дата договора",
    "customer": "Заказчик",
    "contractor": "Подрядчик",
    "total_amount": "Сумма договора",
    "currency": "Валюта",
    "completion_deadline": "Срок выполнения",
}


def field_label_ru(name: str) -> str:
    return FIELD_LABELS_RU.get(name, name)


def render(key: str, **values: object) -> str:
    return TEMPLATES[key].format(**values)
