"""Cheap structural PDF check used at upload (page count, encryption).

Runs in an isolated child when `pipeline_isolation` is on (see jobs/isolation.py) because even
opening a hostile PDF executes native parser code.
"""

from typing import Any

import pymupdf


def inspect_pdf(path: str) -> dict[str, Any]:
    with pymupdf.open(path) as pdf:  # type: ignore[no-untyped-call]
        if pdf.needs_pass or pdf.is_encrypted:
            return {"encrypted": True, "page_count": 0}
        return {"encrypted": False, "page_count": int(pdf.page_count)}
