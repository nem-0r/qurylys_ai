# Vocabulary coverage (deterministic rules, RU/KK)

Scope: every keyword/regex the deterministic layers depend on, what the real corpus actually uses
(171 PDFs, text layer, aggregates only, no content copied) and what was hardened. No model is
involved anywhere. Raw values and evidence are never altered by tolerant matching.

Sources inventoried: `extraction/rules/contract.py`, `normalize.py`, `text.py`, `boq.py`,
`document_processing/tables/vocab.py`, `tables/units.py`, `packages/classifier.py`, validation
unit checks (`validation/rules.py` re-reads units via `normalize_unit`; it has no own list).

## Tolerant matching (new)

`core/textnorm.py` (engine) + `extraction/rules/textnorm.py` (contract vocabulary and page views).
Layers, exact always first; a tolerant reading is tried only for a field/column/label the exact
one did not find:

| Layer | What | Flag |
|---|---|---|
| exact | existing regexes | none |
| folded | NFKC + case-fold, Kazakh letters folded (ә ғ қ ң ө ұ ү һ і ы ё) for matching only, Latin to Cyrillic look-alikes (a b c e h i k m o p t x y), hyphen line-break joins, letter-spaced words (4+ single letters) | `match:folded` |
| fuzzy | OCR confusions (0 o, 3 з, 6 б, 1 l I ! i, rn m, © o) and edit distance <= 1, keywords of 5+ letters; needs an explicit context anchor or a second keyword of a phrase next to it; stems under 8 letters accept a case ending of at most 2 letters; truncated header stems and header words under 6 letters are never fuzzy | `match:fuzzy` |

Mechanism: the page text is copied into a view where damaged keywords are replaced by their
canonical spelling, with an offset map; rules run unchanged on the view; `raw_value`,
`normalized_value` (party names re-cleaned from the original) and evidence offsets/bbox come from
the ORIGINAL text. Flags: contract fields (`flags`), BoQ lines (`flags`: header mapping, total /
section label, unit), package classifier evidence (`match`).

Other safeguards added in the same pass:
* A duration read as plain `day` is re-checked on tolerant views; if a qualifier
  (`күнтізбелік`, `календарных`, `жұмыс`, `рабочих`) was lost to OCR the qualified reading wins
  (fixes the benchmark's silent `кун` -> `day`).
* Total amount with amount-in-words in parentheses (RU + KK number words, `extraction/rules/numwords.py`):
  mismatch keeps the value and adds `amount_words_mismatch` + `needs_review`.
* Context words that REJECT candidates (қосалқы, закон, приказ, оплат, ...) are repairable too, so
  OCR damage cannot silently switch a rejection off.

## Coverage matrix

Legend: Y present, P partial, N gap (reported, not all closed), T tolerant (folded/fuzzy) only.

| Concept | RU forms | KK forms | Exact | Tolerant | Gaps / notes |
|---|---|---|---|---|---|
| Customer | заказчик | тапсырыс беруші | Y | T | case forms only as quoted role; `тапсырысшы` (1 occurrence) N |
| Contractor | подрядчик, исполнитель, поставщик, генподрядчик (new) | мердігер, орындаушы, өнім беруші, жеткізуші (new), бас мердігер (new) | Y | T | subcontractor roles intentionally excluded |
| Contract word | договор, контракт (new) | шарт, келісімшарт | Y | T | `соглашение` / `келісім` only for supplementary agreements |
| Supplementary agreement | дополнительное соглашение | қосымша келісім | Y | T | 70+77 occurrences in corpus |
| Legal forms | ТОО АО ИП ГУ РГУ КГУ РГП КГП НАО + expanded | ЖШС АҚ ЖК ММ РММ КММ КЕАҚ + expanded | Y | T (Latin look-alikes of upper-case abbreviations) | `АҚ` damaged to `АК` is not repairable (ambiguous) |
| Contract number | № / No after договор/шарт/контракт | same | Y | T | `N°` handled; identifiers never rewritten |
| Date | 15 марта 2025, 15.03.2025, ISO | 2025 жылғы 15 наурыз (+ case stems) | Y | T months | OCR-damaged digits not handled |
| Amount label | общая стоимость/сумма, цена/сумма/стоимость договора, стоимость работ | жалпы құны/сомасы/бағасы, шарттың сомасы/бағасы/құны, шарт бағасы | Y | T | `договорная цена` not in corpus |
| Currency | тенге тг тнг ₸ KZT, тыс./млн. | теңге, мың теңге | Y | T (теңге) | thousand multipliers apply to amounts, never rescale BoQ values |
| Amount in words | numbers in parentheses | KK number words | Y (new) | n/a | declension of RU hundreds in oblique cases is partial; unknown word -> no judgement |
| Deadline label | срок выполнения/завершения/окончания работ | орындау/аяқтау мерзімі | Y | T | `срок поставки` (29 occurrences) deliberately NOT a completion deadline; `срок действия` is contract validity |
| Duration units | календарных/рабочих дней, месяцев, лет | күнтізбелік күн, жұмыс күні, ай, жыл | Y | T | `банковских дней` not present in corpus |
| Deadline prepositions | до, по, не позднее, с | дейін, бастап | Y | N | `ішінде`, `кейін`, `в течение`, `после` are not date bounds by design |
| Header: row no | № п/п, поз., номер | № / реттік / нөмір | Y | T | |
| Header: code | шифр, обоснование, код, норматив | негіздеме, шифр | Y | T | |
| Header: description | наименование, описание, содержание | атауы, сипаттама | Y | T | |
| Header: unit | ед. изм., единица/единицы измерения | өлшем бірлігі, өлш. бірл. | Y (`единицы измерения` closed) | T | |
| Header: quantity | кол-во, количество, объем | саны, көлемі | Y | T | |
| Header: unit price / total | цена, стоимость (+ единицу), сумма, всего, итого | бағасы, құны, сомасы, барлығы, жиыны, жалпы | Y (`ст-ть` added) | T | bare `Барлығы` has no role by design |
| Thousand unit note | тыс. тенге/тг/тнг | мың теңге | Y | N | |
| Row labels | итого, всего, в том числе, НДС, без НДС, по разделу | барлығы, жиыны, жалпы, ҚҚС, бөлім бойынша | Y | T | |
| Section labels | раздел, глава, этап | бөлім, тарау | Y | T | |
| Units | м м2 м3 т кг шт компл маш.-ч чел.-ч 100 м2 1000 м3 тыс. шт | дана, текше м, шаршы м, жиынтық, адам-сағ, жұп, мың | Y | T (look-alikes + KK letter folding; ambiguous folded keys dropped) | `чел. чел` artefacts in corpus text |
| Package title | договор, ведомость объемов, чертеж, спецификация | шарт, жұмыс көлемдері, сызба | Y | T (folded/fuzzy on first lines; evidence keeps original line; version `package-title-2`) | |
| Signature/cost-component vocab (boq.py) | составил, проверил, прямые затраты ... | жасаған, тексерген ... | Y | N | bounded lists, anchored; not made tolerant on purpose |

## Corpus mining (171 PDFs, occurrences / documents)

* Customer: заказчик* 861 (127 docs) with case forms ~1500; тапсырыс беруші* ~1300 (60 docs).
* Contractor: подрядчик* ~1350, исполнитель* ~1100, поставщик* ~430, орындаушы* ~1000,
  мердігер* ~420, өнім беруші 195 (49 docs), жеткізуші 11 (5 docs), генподрядчик 5, бас мердігер 2.
* Contract words: договор* ~3300, шарт* ~3500, контракт* 14 (6 docs), келісімшарт 2.
* Legal forms (case-folded counts): ТОО 1780, АО 173, ИП 150, ГУ 100, АҚ 98, РГУ 84, РММ 70.
* Deadlines: `календарных дней` 100, `рабочих дней` 166, `жұмыс күні` 91, `күнтізбелік күн` 8;
  `срок поставки` 29; `орындау мерзімі` 55.
* Headers: `единица измерения` 736 vs `единицы измерения` 557 (66 docs; the genitive was a real gap in
  `_UNIT_ANY`, now closed), `кол-во` 125, `ед. изм` 75, `өлшем бірлік` 55, `ст-ть` 0.
* Currency: тенге 9630, тыс. тенге 447+455 (without space), теңге 454, тнг 278, тг 30.
* Damage indicators: letter-spaced words 351 occurrences in 18 docs, hyphen line breaks 2153 in 138
  docs, digit-inside-Cyrillic-word 43 in 21 docs, mixed-script words ~3960 in 103 docs (mostly
  legitimate Latin names).

## Measured on the real corpus (171 PDFs, text layer)

Before -> after (clean text layers: tolerance is expected to change little):

| Metric | Before | After |
|---|---|---|
| contract_number / customer / contractor found | 63 / 85 / 59 | 64 / 85 / 60 |
| total_amount / currency / completion_deadline | 105 / 60 / 29 | 105 / 60 / 29 |
| contract_date | 8 | 9 |
| BoQ tables item / quantity_statement / summary / resource | 1290 / 67 / 304 / 327 | identical |
| BoQ lines / items / complete items | 37000 / 29856 / 16899 | 37000 / 29856 / 16899 |
| tolerant flags | 0 | 1 field `match:fuzzy`, 1 doc with a `match:folded` row label |
| total amounts flagged `amount_words_mismatch` | n/a | 1 of 105 (verified: digits and words in the document disagree) |

All 4 changed cases were inspected: 2 gains from new vocabulary (`контракт`, number/date), 1 fuzzy
party (typo `общесто` read as `общество`, correct party, name kept as written), 1 label flag
without change of row kinds. Two intermediate regressions found and fixed during measurement
(a truncated header stem `норматива` and the adjective `единичной` were edit-distance matched into
header roles and turned 44 summary tables into other schemas); the final run is identical to the
baseline on tables and lines.

Mutation test (real contract text layers of 69 contract-like documents, keywords damaged
deterministically; rescued value equal to the undamaged baseline):

| Damage | Exact finds | Rescued by tolerance | Rescued value correct |
|---|---|---|---|
| Latin look-alikes | 68 / 321 | 224 | 223 (99.6%) |
| OCR-style (digit swaps, lost/changed letter, 7+ letters) | 157 | 143 (135 `match:fuzzy`) | 141 (98.6%) |
| Hyphen line breaks | 152 | 165 | 164 (99.4%) |
| Letter-spaced | 54 | 193 | 140 (72.5%; the rest are the other-language copy of the same party in bilingual files) |
| Kazakh letters typed as Russian | 318 | 1 | 1 |

An exact hit was never overridden by a tolerant one. These are synthetic damages on real text, not
a measurement of real OCR quality; the OCR benchmark is separate (`docs/ROBUSTNESS_BENCHMARK.md`).
