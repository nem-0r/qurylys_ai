# Decision log (defaults adopted 2026-11-03; owner may override any line)

| # | Decision | Status |
|---|---|---|
| D1 | UUIDv7 primary keys (`uuid_utils`) | default-adopted |
| D2 | Money/quantities as decimal strings in API, NUMERIC in DB | default-adopted |
| D3 | One value per field per extraction_run; BoQ lines in `boq_line` | default-adopted |
| D4 | Own thin `LlmProvider` for extraction/research; LangChain only for assistant; LangGraph only for review | default-adopted |
| D5 | Qdrant (source of truth stays Postgres) | default-adopted |
| D6 | Research docs from goszakup.gov.kz (check reuse terms); 2 bilingual reviewers TBD by owner; supervisor resolves disagreements | NEEDS OWNER (reviewers) |
| D7 | Final 540 calls: 1 cheap hosted model + Qwen3 local; exact choice after pilot | default-adopted, pilot decides |
| D8 | Thesis = Path A; Path B = portfolio/future work | default-adopted |
| D9 | Cut order if late: VLM → OCR → Model Lab; keep RAG + LangGraph (in Armeta job reqs) | default-adopted |
| D10 | VAT: dated table, 12% < 2026-01-01, 16% ≥ 2026-01-01 | adopted (verified) |

## Human gates (orchestrator must stop and ask)
- Freezing research config / glossary / normalization.
- Sending any real document to a hosted API.
- Downloading models > 1 GB.
- Hosted spend beyond pilot (> $3 cumulative).
