# Task for Codex: collect ~100 REAL public construction documents and test the product on them

Owner request (2026-11-06): download about 100 real Kazakhstan construction documents — contracts
(договоры / шарттар) and bills of quantities / estimates (сметы, ведомости объёмов работ, сметная
документация) — from PUBLIC sources, then run them through Qurylys and report how the product does.

## Hard rules (non-negotiable)
- Only publicly accessible pages/files that need NO login, NO captcha solving, NO paywall. Respect
  robots.txt and the site's terms; if a site forbids automated download, skip it and note it.
- Polite crawling: ≤ 1 request/second per host, identify as a generic client (no personal email in
  User-Agent), stop on HTTP 429/403 for that host.
- Store files ONLY under `var/real_docs/` (gitignored). Never `git add` them. Never send their contents
  to any hosted/cloud API. Local processing only (PyMuPDF/OCR/local Ollama is allowed but keep LLM use
  minimal — the laptop is slow).
- Provenance manifest `var/real_docs/MANIFEST.jsonl`: one line per file with
  {id, sha256, url, page_url, source_site, date_obtained, doc_type_guess (contract|boq|other),
  language_guess (ru|kk|mixed), format (pdf|docx|xls/xlsx|zip|image), pages, reuse_terms_text (verbatim
  or "not stated"), notes}. Deduplicate by sha256.
- Reports may contain ONLY aggregate numbers, document ids and field NAMES — never personal data,
  BIN/IIN, names of individuals, signatures or full document text.

## Targets
- ~100 files total: aim ~55 contracts, ~45 BoQ/estimates; a mix of RU, KK and mixed; digital and
  scanned; PDF preferred (also DOCX/XLSX if the product cannot read them yet — count them separately,
  they are a product gap to report).
- Suggested sources (verify accessibility yourself): goszakup.gov.kz public announcement/contract cards
  and attached documentation; regional akimat / state agency public tender documentation pages;
  samruk/ets public procurement portals if openly downloadable; any other official public source.
  Prefer construction (СМР, строительство, капитальный ремонт, реконструкция).

## Test the product (local stack: API http://127.0.0.1:8001 — never 8000)
1. Create ONE project "REAL-DOCS-TEST-<date>" (allow_hosted_llm=false). Upload each PDF with the right
   doc_type via the API; wait for jobs (Celery worker is running).
2. Collect per document: job status, stage errors, pages, scanned pages/OCR, extracted contract fields
   found vs not_found (per field), BoQ lines found, evidence located, language detected, index status,
   validation findings by rule, processing time.
3. Write `docs/REAL_DOCS_EVAL.md`: method, source/coverage tables, aggregate results per doc type and
   language, failure taxonomy with counts and example document ids, product gaps (formats, layouts,
   field patterns the rules miss), and a prioritized fix list with concrete rule/parser changes.
   Mark clearly: product test on public documents, NOT thesis evidence (reuse rights + gold labels pending).
4. Do NOT fix backend code yourself (Claude owns backend/) — put precise fix proposals in the report.
   You MAY add a reusable script `backend/scripts/real_docs_eval.py` (read-only against the API) and
   fix web/ issues you notice.

## Communication
Write progress and questions to `.orchestrator/codex_reports/REAL_DOCS_STATUS.md` (append, timestamped).
Claude reads it, answers in `.orchestrator/CLAUDE_TO_CODEX.md` — check that file at the start of every
iteration and follow it.
