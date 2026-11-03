# Norms corpus manifest

Public Kazakhstan construction norms used for the `norms` retrieval collection. Raw files are NOT
committed: `backend/scripts/fetch_norms.py` downloads them to `var/norms/` (gitignored) and
extracts per-page text with PyMuPDF `page.get_text()`.

Fetched 2026-11-03. All five are bilingual PDFs (Kazakh text first, Russian text after) except
the pricing document, which is almost entirely Russian.

| doc_id | Number | Title | URL | Pages | Size (B) | sha256 |
|---|---|---|---|---|---|---|
| sp_rk_5.01-101-2013 | СП РК 5.01-101-2013 | Земляные сооружения, основания и фундаменты | https://new-shop.ksm.kz/media/egfntd/ntdgo/SP_RK_5.01-101-2013.pdf | 227 | 2204379 | d6d18f2424de... |
| sp_rk_5.01-102-2013 | СП РК 5.01-102-2013 (изм. 18.03.21 № 30-НК) | Основания зданий и сооружений | https://new-shop.ksm.kz/media/egfntd/ntdgo/SP_RK_5.01-102-2013.pdf | 203 | 4082887 | 680796c4ec95... |
| sp_rk_5.01-103-2013 | СП РК 5.01-103-2013 (изм. 18.03.21 № 30-НК) | Свайные фундаменты | https://new-shop.ksm.kz/media/egfntd/ntdgo/SP_RK_5.01-103-2013.pdf | 193 | 4090340 | 68d769e3ae85... |
| sp_rk_5.03-107-2013 | СП РК 5.03-107-2013 | Несущие и ограждающие конструкции (бетонные/железобетонные работы, монтаж, кладка) | https://new-shop.ksm.kz/media/egfntd/ntdgo/SP_RK_5.03-107-2013.pdf | 319 | 3505950 | 77846ff53668... |
| ndcs_rk_8.01-08-2022 | НДЦС РК 8.01-08-2022 (ҚР ҚНБҚ 8.01-08-2022) | Порядок определения сметной стоимости строительства в Республике Казахстан | https://www.gov.kz/uploads/2023/1/5/39d9f4420899c35769a514d2aefad042_original.1254525.pdf | 140 | 1254525 | eca421fd06bf... |

Language: ru + kk (per-chunk detection). Full sha256 values are in `var/norms/<doc_id>.json`.

## Sources

- ksm.kz: "Единый государственный фонд НТД" catalogue page for the Committee for Construction
  (https://new-shop.ksm.kz/egfntd/ntdgo/kds/), operated by РГП «КазСтандарт». Official publisher of
  state normative technical documents.
- gov.kz: official site of the Ministry of Industry and Infrastructure Development (Committee for
  Construction), official edition ("Издание официальное").

## License / reuse note (what the sites state)

- The ksm.kz page footer states "© 2026 РГП «КазСтандарт». Все права защищены." The catalogue is
  called an online standards shop, but the listed state norm files were downloadable without login
  or payment. No explicit open-license text was found for them.
- gov.kz document is marked "Издание официальное" with no separate license statement.
- Normative legal acts are generally public in Kazakhstan, but the exact reuse terms of the
  compiled files are not stated. Therefore: files are kept local only (`var/`, gitignored), used for
  internal retrieval research, and not redistributed. Re-check terms before any public release.

## Known text-extraction caveats

- The Kazakh parts of the ksm.kz PDFs use a broken font mapping: ө/ү/ұ are extracted as ӛ/ҥ/ҧ
  (repaired in `retrieval.chunking.normalize_text`). Tables are flattened to text.
- Kazakh and Russian versions share clause numbers, so `(doc_id, clause_id)` identifies a clause
  in both languages.
- The НДЦС PDF text is almost entirely Russian (only ~7 Kazakh chunks).
