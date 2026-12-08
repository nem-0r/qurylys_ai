"""SHA-256 of the executable code that turns raw outputs into reported numbers (RD §15.2).

The freeze manifest must pin the *code* of normalisation, scoring, matching, grounding,
aggregation, bootstrap and export, plus the research prompt/schema modules — not only the
rule tables and version strings. Hashes are over the exact file bytes, keyed by the path
relative to the ``src`` directory (``qurylys/evaluation/normalize.py``), so they do not depend
on where the repository is checked out.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[2]  # .../backend/src

# Modules whose code determines scores, aggregates and exports (sorted, relative to SRC_ROOT).
EVALUATION_CODE_GLOBS: tuple[str, ...] = (
    "qurylys/evaluation/*.py",
    "qurylys/research/prompts/*.py",
    "qurylys/research/gold.py",
    "qurylys/research/scoring_stage.py",
    "qurylys/research/analysis.py",
    "qurylys/research/invocation.py",
    "qurylys/research/runner.py",
    "qurylys/research/limits.py",
    "qurylys/research/claim_lock.py",
    "qurylys/research/protocol.py",
    "qurylys/research/invariants.py",
    # They also shape what is measured and reported: invariant wiring and dataset validation,
    # the freeze checklist/profile resolution, strict output mode, protocol exports.
    "qurylys/research/dataset.py",
    "qurylys/research/freeze.py",
    "qurylys/research/providers.py",
    "qurylys/research/cli.py",
)
# Files behind the two named hashes stored on experiment_config.
NORMALIZATION_FILES: tuple[str, ...] = ("qurylys/evaluation/normalize.py",)
SCORING_FILES: tuple[str, ...] = (
    "qurylys/evaluation/normalize.py",
    "qurylys/evaluation/scoring.py",
    "qurylys/evaluation/schema.py",
    "qurylys/evaluation/boq_matching.py",
    "qurylys/evaluation/grounding.py",
    "qurylys/evaluation/models.py",
)


def source_sha256(rel: str) -> str:
    """SHA-256 of one source file (path relative to ``SRC_ROOT``)."""
    return hashlib.sha256((SRC_ROOT / rel).read_bytes()).hexdigest()


def combined_sha256(parts: dict[str, str]) -> str:
    blob = json.dumps(parts, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


def files_sha256(rels: tuple[str, ...]) -> dict[str, str]:
    return {rel: source_sha256(rel) for rel in sorted(rels)}


def evaluation_code_files() -> dict[str, str]:
    """{relative path: sha256} for every file matched by ``EVALUATION_CODE_GLOBS``."""
    rels: set[str] = set()
    for pattern in EVALUATION_CODE_GLOBS:
        for path in SRC_ROOT.glob(pattern):
            if path.is_file():
                rels.add(path.relative_to(SRC_ROOT).as_posix())
    return {rel: source_sha256(rel) for rel in sorted(rels)}
