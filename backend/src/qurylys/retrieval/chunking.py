# ruff: noqa: RUF001, RUF003  (Cyrillic/Kazakh letters are the product)
"""Chunking: structure-aware for norms, sliding window as fallback.

Every chunk keeps the source metadata required for citation (doc, clause, page, optional bbox)
and an ``index_version`` so that a re-chunk with changed rules produces new, non-colliding
point ids (see store.point_id).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

INDEX_VERSION = "v1"
DEFAULT_MAX_CHARS = 1200
DEFAULT_OVERLAP = 150


class Corpus(StrEnum):
    NORMS = "norms"
    PROJECT_DOCS = "project_docs"


class Chunk(BaseModel):
    model_config = ConfigDict(frozen=True)

    corpus: Corpus
    doc_id: str
    chunk_id: str = Field(description="Unique within doc_id: '<clause|w>:<ordinal>'")
    title: str
    text: str
    clause_id: str | None = None
    page_no: int | None = None
    bbox: tuple[float, float, float, float] | None = Field(
        default=None, description="[x0, y0, x1, y1], PDF points, top-left origin (DATA_MODEL)"
    )
    language: str = "und"  # ru | kk | und
    project_id: str | None = None
    index_version: str = INDEX_VERSION
    extraction_run_id: str | None = None  # project_docs: the run whose text was indexed

    @model_validator(mode="after")
    def _project_boundary(self) -> Self:
        if self.corpus is Corpus.PROJECT_DOCS and not self.project_id:
            raise ValueError("project_docs chunks require project_id")
        if self.corpus is Corpus.NORMS and self.project_id:
            raise ValueError("norms chunks are global and must not carry project_id")
        return self


# --- language -------------------------------------------------------------------------------

# Letters absent from Russian. The extracted norms use a broken font mapping where
# ө/ү/ұ appear as ӛ/ҥ/ҧ, so those are counted too (and repaired by normalize_text).
_KK_ONLY = set("әғқңөұүһӘҒҚҢӨҰҮҺіІӛҥҧ")
_CYR = re.compile(r"[А-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІіӛҥҧ]")
_FONT_FIX = str.maketrans({"ӛ": "ө", "ҥ": "ү", "ҧ": "ұ", "Ӛ": "Ө"})


def normalize_text(text: str) -> str:
    """Repair known PDF font-mapping artefacts and collapse whitespace noise."""
    text = text.translate(_FONT_FIX).replace("­", "")
    # re-join words hyphenated at line end ("конструк-\nции")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    return text


def detect_language(text: str) -> str:
    """'kk' if Kazakh-only letters are >=1.5% of Cyrillic letters, 'ru' if Cyrillic, else 'und'."""
    letters = _CYR.findall(text)
    if len(letters) < 20:
        return "und"
    kk = sum(1 for c in letters if c in _KK_ONLY)
    return "kk" if kk / len(letters) >= 0.015 else "ru"


# --- structure ------------------------------------------------------------------------------

_UP = "A-ZА-ЯЁӘҒҚҢӨҰҮҺІ"
# "5.2.1 Text", "4.6.14 Text"; also sections "2 НОРМАТИВНЫЕ ССЫЛКИ" and appendices "Б.2 Text".
_CLAUSE = re.compile(rf"^(?P<id>\d{{1,2}}(?:\.\d{{1,3}}){{1,4}})\.?\s+(?=[{_UP}(«\"])")
_SECTION = re.compile(rf"^(?P<id>\d{{1,2}})\s+(?=[{_UP}]{{4,}})")
_APPX = re.compile(rf"^(?P<id>[{_UP}]\.\d{{1,2}}(?:\.\d{{1,2}})?)\s+(?=[{_UP}])")
_TOC_LINE = re.compile(r"\.{4,}|…{2,}|\s\d{1,3}$")
_DOT_LEADER = re.compile(r"\.{5,}")
_PAGE_NO = re.compile(r"^\s*\d{1,3}\s*$")
_RUNNING_HEADER = re.compile(
    r"^\s*(?:ҚР\s+ЕЖ|ҚР\s+ҚНБҚ|СП\s+РК|СН\s+РК|НДЦС\s+РК)\b[^\n]*$", re.IGNORECASE
)


def _clause_start(line: str) -> str | None:
    if _TOC_LINE.search(line):
        return None
    for rx in (_CLAUSE, _SECTION, _APPX):
        m = rx.match(line)
        if m:
            return m.group("id")
    return None


def sliding_window(
    text: str, max_chars: int = DEFAULT_MAX_CHARS, overlap: int = DEFAULT_OVERLAP
) -> list[str]:
    """Split by characters with overlap, preferring to cut at whitespace."""
    if max_chars <= overlap:
        raise ValueError("max_chars must exceed overlap")
    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else []
    out: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            cut = text.rfind(" ", start + max_chars - 200, end)
            if cut > start:
                end = cut
        piece = text[start:end].strip()
        if piece:
            out.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
        nxt = text.find(" ", start)
        if 0 <= nxt < end:
            start = nxt + 1  # do not start mid-word
    return out


def chunk_norm_pages(
    pages: Iterable[tuple[int, str]],
    *,
    doc_id: str,
    title: str,
    language: str | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
    overlap: int = DEFAULT_OVERLAP,
    index_version: str = INDEX_VERSION,
) -> list[Chunk]:
    """Split a norm into clause-level chunks.

    ``pages`` is ``(page_no, text)``. A new clause starts at a line like ``5.2.1 Text`` (or a
    numbered section heading / appendix item). Clauses longer than ``max_chars`` are split with
    a sliding window; each piece keeps the clause_id. Text before the first clause is chunked
    with clause_id=None. ``language`` overrides detection (bilingual files are detected per
    clause).
    """
    # (clause_id, page_no, lines)
    blocks: list[tuple[str | None, int, list[str]]] = [(None, 0, [])]
    for page_no, raw in pages:
        for line in normalize_text(raw).splitlines():
            line = line.strip()
            if not line or _PAGE_NO.match(line) or _RUNNING_HEADER.match(line):
                continue
            cid = _clause_start(line)
            if cid is not None:
                blocks.append((cid, page_no, [line]))
            else:
                if blocks[-1][1] == 0:
                    blocks[-1] = (blocks[-1][0], page_no, blocks[-1][2])
                blocks[-1][2].append(line)

    chunks: list[Chunk] = []
    for clause_id, page_no, lines in blocks:
        body = " ".join(lines).strip()
        if len(body) < 20 or len(_DOT_LEADER.findall(body)) >= 2:
            continue  # empty/tiny block or table-of-contents run
        for piece in sliding_window(body, max_chars, overlap):
            chunks.append(
                Chunk(
                    corpus=Corpus.NORMS,
                    doc_id=doc_id,
                    chunk_id=f"{clause_id or 'pre'}:{len(chunks):05d}",
                    title=title,
                    text=piece,
                    clause_id=clause_id,
                    page_no=page_no or None,
                    language=language or detect_language(piece),
                    index_version=index_version,
                )
            )
    return chunks


def chunk_plain_pages(
    pages: Sequence[tuple[int, str]],
    *,
    corpus: Corpus,
    doc_id: str,
    title: str,
    project_id: str | None = None,
    language: str | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
    overlap: int = DEFAULT_OVERLAP,
    index_version: str = INDEX_VERSION,
    extraction_run_id: str | None = None,
) -> list[Chunk]:
    """Fallback: per-page sliding window (no structure assumed; page_no preserved)."""
    chunks: list[Chunk] = []
    for page_no, raw in pages:
        for piece in sliding_window(normalize_text(raw), max_chars, overlap):
            chunks.append(
                Chunk(
                    corpus=corpus,
                    doc_id=doc_id,
                    chunk_id=f"w:{len(chunks):05d}",
                    title=title,
                    text=piece,
                    page_no=page_no,
                    language=language or detect_language(piece),
                    project_id=project_id,
                    index_version=index_version,
                    extraction_run_id=extraction_run_id,
                )
            )
    return chunks
