# ruff: noqa: RUF001
"""Deterministic post-checks on a model answer: grounding gate and citation validation.

Pure functions (no I/O), unit-tested with scripted models. The runner applies them; the
model never sees or controls them.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

NOT_FOUND = "не найдено в документах"
UNSUPPORTED_FALLBACK = (
    "не найдено в документах: для этого вопроса не удалось получить данные из инструментов. "
    "Уточните вопрос (укажите документ или поле), я проверю по данным проекта. "
    "Сұрақты нақтылаңыз (құжат немесе өріс), жоба деректері бойынша тексеремін."
)
UNGROUNDED_FALLBACK = (
    "не найдено в документах: ответ модели содержал числа, которых нет в данных проекта "
    "и результатах инструментов, поэтому он не показан. Уточните вопрос (документ, поле) - "
    "я проверю по данным проекта. "
    "Модель жауабында жоба деректерінде жоқ сандар болды, сондықтан жауап көрсетілмейді; "
    "сұрақты нақтылаңыз."
)
RETRY_NUDGE = (
    "[system-check] Ты ответил без вызова инструментов. Факты о документах, нормах и числах "
    "нельзя брать из памяти и нельзя отвечать «не найдено», не проверив. Вызови подходящий "
    "инструмент сейчас: поля/значения документа -> get_extracted_fields (document_id из "
    "вопроса); нормы СП/СН -> search_norms; текст документов -> search_documents; "
    "арифметика сметы -> calculate_boq_line; метаданные -> get_document_metadata. "
    "Сұрақ қазақша болса да құралды шақыр (шарт=договор, күні=дата, сома=сумма, "
    "мерзім=срок, құжат=документ, құбыр=труба)."
)

_REFUSAL = re.compile(
    r"юридическ|не сертифицирован|не является сертифицирован|не делаю .*вывод"
    r"|құқықтық|сертификатталма|сертификатталған",
    re.IGNORECASE,
)
_TOOL_NAMES = (
    "search_documents",
    "search_norms",
    "get_document_metadata",
    "get_extracted_fields",
    "retrieve_source_evidence",
    "calculate_boq_line",
    "list_findings",
)


def is_refusal_or_question(answer: str) -> bool:
    """Legal-opinion refusals and clarifying questions legitimately need no tool."""
    text = answer.strip()
    return bool(_REFUSAL.search(text)) or text.endswith("?")


def needs_tool_retry(answer: str, executed_tools: int) -> bool:
    """Grounding gate trigger: a final answer in a turn where no tool ran (not a refusal)."""
    return executed_tools == 0 and not is_refusal_or_question(answer)


def unsupported_fallback(answer: str) -> str:
    """Replacement for a still-tool-less answer: never an unsupported claim.

    A plain "не найдено" is kept as is; anything else (figures, parties, dates stated
    without any tool evidence) becomes the explicit "not found / please clarify" text."""
    if answer.strip().lower().rstrip(".") == NOT_FOUND:
        return NOT_FOUND
    return UNSUPPORTED_FALLBACK


# --- citations ---------------------------------------------------------------------------

_BRACKET = re.compile(r"\[([^\[\]\n]{1,80})\]")
_REF_TOKEN = re.compile(r"^(?:ref|source|src|источник|дереккөз)?\s*[:№#]?\s*[Ss]\s?(\d+)$")


def normalize_citations(
    answer: str, known_refs: Iterable[str], tool_names: Iterable[str] = _TOOL_NAMES
) -> tuple[str, list[str]]:
    """Return (answer with bracket citations normalised, warnings).

    * `[s1]`, `[S 1]`, `[ref: S1]`, `[S1, S2]` -> `[S1]`, `[S1][S2]` (case/format drift);
    * a ref id no tool produced is removed from the text -> `unknown_citation_ref:Sn`;
    * a tool name used as a citation (`[calculate_boq_line]`) is removed ->
      `tool_name_as_citation:<name>`.
    Other bracketed text (e.g. clause numbers) is left untouched."""
    known = set(known_refs)
    names = set(tool_names)
    warnings: list[str] = []

    def fix(m: re.Match[str]) -> str:
        inner = m.group(1).strip()
        if inner in names:
            w = f"tool_name_as_citation:{inner}"
            if w not in warnings:
                warnings.append(w)
            return ""
        parts = [p.strip() for p in re.split(r"[,;]", inner) if p.strip()]
        ids: list[str] = []
        for p in parts:
            tok = _REF_TOKEN.match(p)
            if tok is None:
                return m.group(0)  # not a citation group: leave verbatim
            ids.append(f"S{int(tok.group(1))}")
        if not ids:
            return m.group(0)
        out: list[str] = []
        for rid in dict.fromkeys(ids):
            if rid in known:
                out.append(f"[{rid}]")
            else:
                w = f"unknown_citation_ref:{rid}"
                if w not in warnings:
                    warnings.append(w)
        return "".join(out)

    fixed = _BRACKET.sub(fix, answer)
    fixed = re.sub(r"[ \t]+([.,;:])", r"\1", fixed)
    fixed = re.sub(r"[ \t]{2,}", " ", fixed).strip()
    return fixed, warnings
