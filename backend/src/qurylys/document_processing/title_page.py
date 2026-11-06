"""Bounded first-page text blocks for document inventory evidence (native child only)."""

# mypy: disable-error-code="no-untyped-call"
from typing import Any

from qurylys.document_processing import pdf


def first_page_blocks(path: str) -> list[dict[str, Any]]:
    """Executed only in the existing supervised native-parser child."""
    with pdf.open_pdf(path) as document:
        page = document[0]
        blocks = pdf.extract_blocks_from_page(page, 1)
        return [
            {
                "page_no": 1,
                "text": block.text[:1000],
                "bbox": list(block.bbox),
                "page_width": float(page.rect.width),
                "page_height": float(page.rect.height),
            }
            for block in blocks[:12]
        ]
