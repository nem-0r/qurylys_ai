import type { Finding } from "./api/types";
import type { Locale } from "./locale-store";
import { formatAmount, formatDecimal } from "./decimal";

type Pair = readonly [string, string];
const ruleLabels: Record<string, Pair> = {
  "boq.unparseable_number.v1": ["Распознавание числа", "Санды тану"],
  "boq.number_ambiguous.v1": ["Неоднозначное число", "Бірмәнді емес сан"],
  "boq.missing_value.v1": ["Обязательные значения", "Міндетті мәндер"],
  "boq.line_arithmetic.v1": ["Арифметика позиции", "Позиция арифметикасы"],
  "boq.nonpositive.v1": ["Положительные значения", "Оң мәндер"],
  "boq.unknown_unit.v1": ["Единица измерения", "Өлшем бірлігі"],
  "boq.duplicate_code.v1": ["Повтор позиции", "Позицияның қайталануы"],
  "boq.no_lines.v1": ["Позиции ведомости", "Ведомость позициялары"],
  "boq.total_missing.v1": ["Итог ведомости", "Ведомость қорытындысы"],
  "boq.sum_skipped.v1": ["Полнота суммы позиций", "Позициялар сомасының толықтығы"],
  "boq.sum_total.v1": ["Сумма позиций и итог", "Позициялар сомасы мен қорытынды"],
  "boq.subtotal.v1": ["Подитог раздела", "Бөлімнің аралық қорытындысы"],
  "boq.vat_total.v1": ["Итог с НДС", "ҚҚС-пен қорытынды"],
  "boq.vat_rate.v1": ["Ставка НДС", "ҚҚС мөлшерлемесі"],
  "contract.number_homoglyph.v1": ["Символы номера договора", "Шарт нөмірінің таңбалары"],
  "llm.unlocated.v1": ["Источник значения", "Мәннің дереккөзі"],
  "contract.amount_words_mismatch.v1": ["Сумма прописью и цифрами", "Жазбаша сома мен цифрлар"],
  "field.ocr_low_quality.v1": ["Качество скана", "Сканер сапасы"],
  "field.fuzzy_match.v1": ["Поиск с учётом ошибок OCR", "OCR қателері ескерілген іздеу"],
  "rule_error.v1": ["Ошибка выполнения правил", "Ережелерді орындау қатесі"],
  "compare.selection.v1": ["Выбор документов для сравнения", "Салыстыру үшін құжаттарды таңдау"],
  "compare.contract_boq_total.v1": ["Сумма договора и ведомости", "Шарт пен ведомость сомасы"],
};
export function findingRuleLabel(ruleId: string, locale: Locale): string {
  return ruleLabels[ruleId]?.[locale === "kk" ? 1 : 0] ?? `${locale === "kk" ? "Ереже" : "Правило"}: ${ruleId}`;
}
export type FindingCopyInput = Pick<Finding, "rule_id" | "explanation"> & Partial<Pick<Finding, "details" | "affected_lines" | "category">>;
const ruleText: Record<string, Pair> = {
  "boq.unparseable_number.v1": ["Значение не распознано как число. Арифметическая проверка строки пропущена.", "Мән сан ретінде танылмады. Жолдың арифметикалық тексеруі өткізілмеді."],
  "boq.number_ambiguous.v1": ["Числовой разделитель допускает два прочтения; принято десятичное. Требуется проверка.", "Сан бөлгішін екі түрлі түсінуге болады; ондық бөлгіш ретінде қабылданды. Тексеру қажет."],
  "boq.missing_value.v1": ["Не извлечены обязательные значения. Арифметическая проверка строки пропущена.", "Міндетті мәндер алынбады. Жолдың арифметикалық тексеруі өткізілмеді."],
  "boq.line_arithmetic.v1": ["Произведение количества и цены не совпадает со стоимостью позиции.", "Саны мен бағасының көбейтіндісі позиция құнына сәйкес келмейді."],
  "boq.nonpositive.v1": ["Ожидается положительное количество или цена; получено неположительное значение.", "Оң сан немесе баға күтіледі; нөл не теріс мән алынды."],
  "boq.unknown_unit.v1": ["Единица измерения отсутствует в справочнике единиц.", "Өлшем бірлігі анықтамалықта жоқ."],
  "boq.duplicate_code.v1": ["Позиция с тем же объёмом и стоимостью повторяется: возможен двойной учёт.", "Көлемі мен құны бірдей позиция қайталанады: екі рет есептелуі мүмкін."],
  "boq.no_lines.v1": ["В ведомости не извлечено ни одной позиции.", "Ведомостан бірде-бір позиция алынбады."],
  "boq.total_missing.v1": ["Итог ведомости не найден. Проверка суммы позиций пропущена.", "Ведомость қорытындысы табылмады. Позициялар сомасын тексеру өткізілмеді."],
  "boq.sum_skipped.v1": ["У части позиций нет распознанной стоимости. Проверка суммы пропущена.", "Кейбір позициялардың құны танылмады. Соманы тексеру өткізілмеді."],
  "boq.sum_total.v1": ["Сумма стоимостей позиций не совпадает с итогом ведомости.", "Позициялар құнының сомасы ведомость қорытындысына сәйкес келмейді."],
  "boq.subtotal.v1": ["Сумма позиций раздела не совпадает с его подитогом.", "Бөлім позицияларының сомасы оның аралық қорытындысына сәйкес келмейді."],
  "boq.vat_total.v1": ["Сумма итога и НДС не совпадает с указанным итогом с НДС.", "Қорытынды мен ҚҚС сомасы көрсетілген ҚҚС-пен қорытындыға сәйкес келмейді."],
  "boq.vat_rate.v1": ["НДС по указанной ставке не совпадает с суммой НДС в документе.", "Көрсетілген мөлшерлеме бойынша ҚҚС құжаттағы ҚҚС сомасына сәйкес келмейді."],
  "contract.number_homoglyph.v1": ["В номере договора есть латинские буквы, похожие на кириллические. Исходное значение не изменено; требуется проверка.", "Шарт нөмірінде кириллицаға ұқсас латын әріптері бар. Бастапқы мән өзгертілмеді; тексеру қажет."],
  "contract.amount_words_mismatch.v1": ["Сумма прописью не совпадает с цифрами. Значение не изменено; проверьте по оригиналу.", "Жазбаша сома цифрлармен сәйкес келмейді. Мән өзгертілмеді; төлнұсқамен тексеріңіз."],
  "field.ocr_low_quality.v1": ["Низкое качество скана — проверьте по оригиналу.", "Сканердің сапасы төмен — төлнұсқамен тексеріңіз."],
  "field.fuzzy_match.v1": ["Найдено с учётом ошибок OCR. Значение взято из исходного текста; проверьте при необходимости.", "OCR қателері ескеріліп табылды. Мән бастапқы мәтіннен алынды; қажет болса тексеріңіз."],
  "llm.unlocated.v1": ["Значение получено моделью, но источник в документе не найден. Требуется проверка.", "Мән модельден алынды, бірақ құжаттан дереккөзі табылмады. Тексеру қажет."],
  "rule_error.v1": ["Группа правил завершилась ошибкой. Результаты этой группы неполны.", "Ережелер тобы қатемен аяқталды. Бұл топтың нәтижелері толық емес."],
  "compare.selection.v1": ["Есть несколько документов одного типа. Для сравнения выбран последний загруженный; подтвердите выбор.", "Бір түрдегі бірнеше құжат бар. Салыстыруға соңғы жүктелгені таңдалды; таңдауды растаңыз."],
  "compare.contract_boq_total.v1": ["Сравнение суммы договора с вариантами итога ведомости требует проверки.", "Шарт сомасын ведомость қорытындысының нұсқаларымен салыстыруды тексеру қажет."],
};
const reasons: Record<string, Pair> = {
  date_missing: ["Дата договора не извлечена.", "Шарт күні алынбады."],
  spans_boundary: ["Срок договора пересекает дату смены ставки НДС.", "Шарт мерзімі ҚҚС мөлшерлемесінің өзгеру күнін қамтиды."],
  single: ["Ставка определена по дате договора.", "Мөлшерлеме шарт күні бойынша анықталды."],
  deadline_unknown: ["Ставка определена по дате договора; срок договора не установлен.", "Мөлшерлеме шарт күні бойынша анықталды; шарт мерзімі белгіленбеді."],
};
const labels: Record<string, Pair> = {
  quantity: ["Количество", "Саны"], unit_price: ["Цена", "Бағасы"], computed: ["Расчёт", "Есеп"], stated: ["В документе", "Құжатта"],
  difference: ["Разница", "Айырмасы"], tolerance: ["Допуск", "Рұқсат етілген ауытқу"], computed_sum: ["Сумма позиций", "Позициялар сомасы"],
  contract_total: ["Сумма договора", "Шарт сомасы"],
};
function decimal(value: unknown, amount = true): string | null {
  return typeof value === "string" && /^[+-]?\d+(?:\.\d+)?$/.test(value) ? (amount ? formatAmount(value) : formatDecimal(value)) : null;
}
/** No arithmetic or inferred translation: templates are keyed to known backend rule versions. */
export function findingCopy(finding: FindingCopyInput, locale: Locale): { text: string; known: boolean; facts: string[]; sourceLabel: string } {
  const i = locale === "kk" ? 1 : 0;
  const details = finding.details ?? {};
  let text = ruleText[finding.rule_id]?.[i];
  if (finding.rule_id === "compare.contract_boq_total.v1") {
    if (typeof details.missing === "string") text = i ? "Деректер жеткіліксіз. Шарт пен ведомосты салыстыру өткізілмеді." : "Недостаточно данных. Сравнение договора и ведомости пропущено.";
    else if (finding.category === "document_inconsistency") text = i ? "Шарт сомасы ведомость нұсқаларының біріне сәйкес келеді." : "Сумма договора согласуется с одним из вариантов ведомости.";
    else if (details.vat_rate_certain === false) text = i ? "Қолданылатын ҚҚС мөлшерлемесі белгісіз. Салыстыру нәтижесін сарапшы тексеруі қажет." : "Применимая ставка НДС не определена однозначно. Результат сравнения требует экспертной проверки.";
  }
  const facts: string[] = [];
  for (const [key, label] of Object.entries(labels)) {
    const value = decimal(details[key], key !== "quantity");
    if (value !== null) facts.push(`${label[i]}: ${value}`);
  }
  const parts = details.tolerance_parts;
  if (parts && typeof parts === "object" && !Array.isArray(parts)) {
    const partLabels: Record<string, Pair> = {
      configured: ["Настроенный допуск", "Бапталған ауытқу"],
      total_rounding: ["Округление стоимости", "Құнды дөңгелектеу"],
      unit_price_rounding: ["Округление цены", "Бағаны дөңгелектеу"],
      quantity_rounding: ["Округление количества", "Санды дөңгелектеу"],
    };
    for (const [key, label] of Object.entries(partLabels)) {
      const value = decimal((parts as Record<string, unknown>)[key]);
      if (value !== null) facts.push(`${label[i]}: ${value}`);
    }
  }
  const scale = details.scale_reading ?? details.scale_hint;
  if (scale === "total_in_thousands" || scale === "price_in_thousands") {
    const value = scale === "total_in_thousands" ? ["стоимость строки", "жол құны"][i] : ["цена", "баға"][i];
    if (details.scale_reading && details.scale_evidence !== false) {
      facts.push(i ? `Құжаттағы өлшем бірлігі бойынша ${value} мың теңгемен көрсетілген. Мәндер өзгертілмеді.` : `По единицам документа ${value} указана в тыс. тенге. Значения не изменены.`);
      if (finding.rule_id === "boq.line_arithmetic.v1") text = i ? "Мың теңге бірлігін ескергенде мәндер сәйкес келеді; қолмен тексеру қажет." : "Значения согласуются при учёте тыс. тенге; требуется ручная проверка.";
    } else {
      facts.push(i ? `Болжам: ${value} мың теңгемен болуы мүмкін; құжатта растау жоқ. Мәндер өзгертілмеді.` : `Предположение: ${value} может быть в тыс. тенге; подтверждения в документе нет. Значения не изменены.`);
    }
  }
  const reason = typeof details.vat_decision === "string" ? reasons[details.vat_decision] : undefined;
  if (reason) facts.push(reason[i]);
  return { text: text ?? finding.explanation, known: text !== undefined, facts, sourceLabel: i ? "Сервердің бастапқы түсіндірмесі" : "Исходное объяснение сервера" };
}
/** Backend v1 exposes variant labels, but no basis/code: recognize its exact controlled grammar. */
export function findingVariantLabel(label: unknown, locale: Locale): string | null {
  if (typeof label !== "string") return null;
  const match = /^(сумма позиций|итог ведомости с НДС|итог ведомости)(?: (\+ НДС|без НДС) (\d+(?:\.\d+)?)%)?$/.exec(label);
  if (!match) return null;
  const i = locale === "kk" ? 1 : 0;
  const bases: Record<string, Pair> = {
    "сумма позиций": ["Сумма позиций", "Позициялар сомасы"],
    "итог ведомости": ["Итог ведомости", "Ведомость қорытындысы"],
    "итог ведомости с НДС": ["Итог ведомости с НДС", "ҚҚС-пен ведомость қорытындысы"],
  };
  const suffix = !match[2] ? "" : match[2] === "+ НДС" ? (i ? `; ҚҚС қосылған (${match[3]}%)` : `; с добавлением НДС (${match[3]}%)`) : (i ? `; ҚҚС алынып тасталған (${match[3]}%)` : `; за вычетом НДС (${match[3]}%)`);
  return bases[match[1]][i] + suffix;
}
// Compatibility export; all presentation uses the shared formatter.
export { formatDisplayDateTime as findingDate } from "./date-time";
