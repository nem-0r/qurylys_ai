# ruff: noqa: RUF001  (Cyrillic/Kazakh letters are the product)
"""Download a few PUBLIC Kazakhstan construction norms and extract per-page text.

Raw PDFs and extracted text go to ``<repo>/var/norms/`` (gitignored). Nothing is committed
except datasets/norms/MANIFEST.md, which documents provenance.

Usage (from backend/): uv run python scripts/fetch_norms.py [--force]
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = REPO_ROOT / "var" / "norms"
KSM = "https://new-shop.ksm.kz/media/egfntd/ntdgo/"


@dataclass(frozen=True)
class NormSource:
    doc_id: str
    number: str
    title: str
    url: str
    language: str  # ru | kk | mixed


SOURCES: list[NormSource] = [
    NormSource(
        "sp_rk_5.01-101-2013",
        "СП РК 5.01-101-2013",
        "Земляные сооружения, основания и фундаменты",
        KSM + "SP_RK_5.01-101-2013.pdf",
        "ru",
    ),
    NormSource(
        "sp_rk_5.01-102-2013",
        "СП РК 5.01-102-2013",
        "Основания зданий и сооружений",
        KSM + "SP_RK_5.01-102-2013.pdf",
        "ru",
    ),
    NormSource(
        "sp_rk_5.01-103-2013",
        "СП РК 5.01-103-2013",
        "Свайные фундаменты",
        KSM + "SP_RK_5.01-103-2013.pdf",
        "ru",
    ),
    NormSource(
        "sp_rk_5.03-107-2013",
        "СП РК 5.03-107-2013",
        "Несущие и ограждающие конструкции",
        KSM + "SP_RK_5.03-107-2013.pdf",
        "ru",
    ),
    NormSource(
        "ndcs_rk_8.01-08-2022",
        "НДЦС РК 8.01-08-2022 (ҚР ҚНБҚ 8.01-08-2022)",
        "Порядок определения сметной стоимости строительства в Республике Казахстан",
        "https://www.gov.kz/uploads/2023/1/5/39d9f4420899c35769a514d2aefad042_original.1254525.pdf",
        "mixed",
    ),
]


def fetch(src: NormSource, force: bool) -> dict[str, object]:
    pdf_path = OUT_DIR / f"{src.doc_id}.pdf"
    if force or not pdf_path.exists():
        r = httpx.get(
            src.url,
            follow_redirects=True,
            timeout=180,
            headers={"User-Agent": "Mozilla/5.0 (qurylys-research)"},
        )
        r.raise_for_status()
        if not r.content.startswith(b"%PDF"):
            raise RuntimeError(f"{src.url} did not return a PDF")
        pdf_path.write_bytes(r.content)
    data = pdf_path.read_bytes()
    pages: list[dict[str, object]] = []
    with pymupdf.open(pdf_path) as doc:
        for i, page in enumerate(doc, start=1):
            pages.append({"page_no": i, "text": page.get_text()})
    meta = {
        "doc_id": src.doc_id,
        "number": src.number,
        "title": src.title,
        "url": src.url,
        "language": src.language,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "page_count": len(pages),
        "pages": pages,
    }
    (OUT_DIR / f"{src.doc_id}.json").write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
    return meta


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for src in SOURCES:
        m = fetch(src, args.force)
        chars = sum(len(str(p["text"])) for p in m["pages"])  # type: ignore[attr-defined]
        print(
            f"{src.doc_id}: {m['page_count']} pages, {m['size_bytes']} bytes, {chars} chars, "
            f"sha256={str(m['sha256'])[:12]}"
        )


if __name__ == "__main__":
    main()
