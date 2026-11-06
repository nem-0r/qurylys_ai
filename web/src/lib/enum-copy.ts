/** Backend enum vocabulary. Raw payload inspectors retain original codes. */
export const ruEnums = {
  tableMode: { ruled: "Таблица с границами", borderless: "Таблица без границ", grid: "Таблица с границами" },
  jobError: { storage_capacity: "Недостаточно места в хранилище", corrupt_pdf: "Повреждённый PDF", encrypted_pdf: "Зашифрованный PDF", empty_pdf: "Пустой PDF", pipeline_failed: "Ошибка обработки", runner_not_configured: "Обработчик не настроен", internal: "Внутренняя ошибка", persist_error: "Ошибка сохранения", resource_limit: "Лимит ресурсов", lease_expired: "Истекло время обработки" },
  failureKind: { infra: "Инфраструктура", model: "Ответ модели" },
  finishReason: { stop: "Ответ завершён", length: "Лимит длины", tool_calls: "Вызов инструментов", function_call: "Вызов функции", content_filter: "Фильтр содержимого" },
  runKind: { pilot: "Пилотный", final: "Итоговый" },
  analysisVariant: { ALL: "Все вызовы", EXCL_INFRA: "Без ошибок инфраструктуры" },
  conditions: {
    RU_STANDARD: "Русский · стандартная терминология", RU_VARIANT: "Русский · вариативная терминология",
    KZ_STANDARD: "Казахский · стандартная терминология", KZ_VARIANT: "Казахский · вариативная терминология",
    MIXED_STANDARD: "Смешанный · стандартная терминология", MIXED_VARIANT: "Смешанный · вариативная терминология",
  },
  provenance: { rule: "Правило", model: "Модель", llm: "Модель LLM", Decimal: "Точная арифметика" },
};
type EnumDictionary = { [D in keyof typeof ruEnums]: { [K in keyof (typeof ruEnums)[D]]: string } };
export const kkEnums: EnumDictionary = {
  tableMode: { ruled: "Шекаралары бар кесте", borderless: "Шекарасыз кесте", grid: "Шекаралары бар кесте" },
  jobError: { storage_capacity: "Қоймада бос орын жеткіліксіз", corrupt_pdf: "Бүлінген PDF", encrypted_pdf: "Шифрланған PDF", empty_pdf: "Бос PDF", pipeline_failed: "Өңдеу қатесі", runner_not_configured: "Өңдегіш бапталмаған", internal: "Ішкі қате", persist_error: "Сақтау қатесі", resource_limit: "Ресурстар шегі", lease_expired: "Өңдеу уақыты аяқталды" },
  failureKind: { infra: "Инфрақұрылым", model: "Модель жауабы" },
  finishReason: { stop: "Жауап аяқталды", length: "Ұзындық шегі", tool_calls: "Құралдарды шақыру", function_call: "Функцияны шақыру", content_filter: "Мазмұн сүзгісі" },
  runKind: { pilot: "Пилоттық", final: "Қорытынды" },
  analysisVariant: { ALL: "Барлық шақырулар", EXCL_INFRA: "Инфрақұрылым қателерінсіз" },
  conditions: {
    RU_STANDARD: "Орысша · стандартты терминология", RU_VARIANT: "Орысша · баламалы терминология",
    KZ_STANDARD: "Қазақша · стандартты терминология", KZ_VARIANT: "Қазақша · баламалы терминология",
    MIXED_STANDARD: "Аралас · стандартты терминология", MIXED_VARIANT: "Аралас · баламалы терминология",
  },
  provenance: { rule: "Ереже", model: "Модель", llm: "LLM моделі", Decimal: "Дәл арифметика" },
};
const conditionAliases: Record<string, keyof typeof ruEnums.conditions> = {
  RU_S: "RU_STANDARD", RU_V: "RU_VARIANT", KZ_S: "KZ_STANDARD", KZ_V: "KZ_VARIANT", MIX_S: "MIXED_STANDARD", MIX_V: "MIXED_VARIANT",
};
export function canonicalCondition(value: string): string {
  return Object.hasOwn(conditionAliases, value) ? conditionAliases[value] : value;
}
