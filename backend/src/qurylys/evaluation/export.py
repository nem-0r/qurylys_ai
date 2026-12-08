"""CSV and manifest export (ANALYSIS_PLAN §9).

UTF-8 (no BOM), comma-separated, header row, ``.`` decimal, no thousands separators,
``\\n`` line endings. Column names and order are fixed by ``COLUMNS`` and verified against the
row dataclasses on every write. Floats are written as plain decimals rounded to 12 places so
re-runs are byte-identical. ``manifest.json`` carries the freeze manifest, the ANALYSIS_PLAN
sha256 and per-CSV row counts; ``generated_at`` is supplied by the caller (not read from the
clock) so that identical inputs give identical bytes.
"""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import io
import json
import os
import stat
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path

from qurylys.evaluation.aggregate import ANALYSIS_VERSION, AnalysisResult, ErrorCategoryRow
from qurylys.evaluation.models import (
    AgreementRow,
    CallRow,
    FieldScoreRow,
    SpuriousRow,
)
from qurylys.evaluation.normalize import NORMALIZATION_VERSION, normalization_sha256
from qurylys.evaluation.scoring import SCORING_VERSION, scoring_sha256

COLUMNS: Mapping[str, tuple[str, ...]] = {
    "calls.csv": (
        "experiment_id", "config_id", "run_id", "run_kind", "freeze_sha256", "call_id",
        "order_position", "sample_id", "doc_type", "condition", "language", "terminology",
        "repetition", "attempts", "outcome", "failure_kind", "finish_reason", "input_tokens",
        "output_tokens", "cost_usd", "latency_ms", "rendered_prompt_sha256", "raw_text_sha256",
    ),
    "field_scores.csv": (
        "call_id", "sample_id", "doc_type", "condition", "language", "terminology", "repetition",
        "field_name", "line_key", "match_method", "gold_canonical", "gold_not_present",
        "predicted_raw", "predicted_canonical", "grounded", "is_correct", "error_category",
        "scoring_version",
    ),
    "doc_condition_accuracy.csv": (
        "analysis_variant", "doc_type", "sample_id", "condition", "field_name", "n_reps_used",
        "accuracy",
    ),
    "condition_accuracy.csv": (
        "analysis_variant", "doc_type", "condition", "field_name", "n_docs", "accuracy",
        "ci_low", "ci_high",
    ),
    "contrasts.csv": (
        "analysis_variant", "doc_type", "contrast_id", "family", "field_name", "estimate_pp",
        "ci_low_pp", "ci_high_pp", "B", "bootstrap_seed", "p_boot", "p_holm", "decision",
        "n_docs", "n_neg", "n_zero", "n_pos",
    ),
    "error_categories.csv": (
        "doc_type", "condition", "field_name", "error_category", "count", "proportion",
        "denominator",
    ),
    "boq_spurious_lines.csv": (
        "call_id", "sample_id", "condition", "repetition", "n_pred_lines", "n_matched",
        "n_spurious",
    ),
    "agreement.csv": (
        "doc_type", "field_name", "n_units", "n_agree", "pct_agreement", "cohen_kappa",
        "n_adjudicated", "n_excluded",
    ),
}  # fmt: skip


def format_cell(v: object) -> str:
    """bool -> true/false; None -> empty; float -> plain decimal (12 dp, no exponent)."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        d = Decimal(repr(round(v, 12)))
        text = format(d.normalize(), "f")
        return "0" if text in ("-0", "") else text
    return str(v)


def write_csv(
    path: Path,
    filename: str,
    rows: Sequence[object],
    *,
    header_rename: Mapping[str, str] | None = None,
) -> int:
    """Write ``rows`` (dataclass instances) under the header of ``filename``; returns count.

    ``header_rename`` only relabels header cells (attribute -> printed name); used to print
    ``p_holm`` as ``p_holm_exploratory`` under profiles where Holm is not the primary decision.
    """
    columns = COLUMNS[filename]
    header = tuple((header_rename or {}).get(c, c) for c in columns)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        for r in rows:
            names = tuple(f.name for f in dataclasses.fields(r))  # type: ignore[arg-type]
            if names != columns:
                raise ValueError(f"{filename}: row fields {names} != spec columns {columns}")
            w.writerow([format_cell(getattr(r, c)) for c in columns])
    return len(rows)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_all(
    out_dir: Path,
    *,
    calls: Sequence[CallRow],
    field_scores: Sequence[FieldScoreRow],
    analysis: AnalysisResult,
    error_categories: Sequence[ErrorCategoryRow],
    spurious: Sequence[SpuriousRow],
    agreement: Sequence[AgreementRow],
    freeze_manifest: Mapping[str, object],
    analysis_code_commit: str,
    analysis_plan_path: Path,
    generated_at: str,
    analysis_kind: str = "final",
    holm_exploratory: bool = False,
) -> dict[str, object]:
    """Write all §9 files into ``out_dir`` and return the manifest dict.

    ``analysis_kind`` = ``final`` (confirmatory, frozen config) or ``pilot`` (labelled, never
    confirmatory; ANALYSIS_PLAN §1 admits only final runs for the confirmatory analysis).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    tables: dict[str, Sequence[object]] = {
        "calls.csv": calls,
        "field_scores.csv": field_scores,
        "doc_condition_accuracy.csv": analysis.doc_condition,
        "condition_accuracy.csv": analysis.condition_accuracy,
        "contrasts.csv": analysis.contrasts,
        "error_categories.csv": error_categories,
        "boq_spurious_lines.csv": spurious,
        "agreement.csv": agreement,
    }
    rename = {"p_holm": "p_holm_exploratory"} if holm_exploratory else None
    counts = {
        name: write_csv(
            out_dir / name, name, rows, header_rename=rename if name == "contrasts.csv" else None
        )
        for name, rows in tables.items()
    }
    manifest: dict[str, object] = {
        "analysis_kind": analysis_kind,
        "label": "PILOT - not confirmatory" if analysis_kind == "pilot" else "FINAL",
        "freeze_manifest": dict(freeze_manifest),
        "analysis_code_commit": analysis_code_commit,
        "analysis_plan_sha256": sha256_file(analysis_plan_path),
        "generated_at": generated_at,
        "row_counts": counts,
        "versions": {
            "analysis_version": ANALYSIS_VERSION,
            "normalization_version": NORMALIZATION_VERSION,
            "normalization_sha256": normalization_sha256(),
            "scoring_version": SCORING_VERSION,
            "scoring_sha256": scoring_sha256(),
        },
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest


# A final 540-call export is far below this bound. API reads must remain bounded
# even when an operator accidentally points a persisted manifest at a giant file.
MAX_EXPORT_BYTES = 64 * 1024 * 1024
MAX_EXPORT_ROWS = 100_000


def read_export_bytes(export_manifest: Mapping[str, object], name: str) -> bytes:
    """Read one allowlisted persisted CSV, confined to its recorded export directory.

    Hash the exact byte snapshot returned to the caller (never hash then reopen).
    Filenames and filesystem paths are never supplied by an API caller.
    """
    if name not in COLUMNS:
        raise ValueError("Unsupported analysis export")
    if not isinstance(export_manifest, Mapping):
        raise ValueError("Invalid analysis export manifest")
    files, out_dir = export_manifest.get("files"), export_manifest.get("out_dir")
    if not isinstance(files, Mapping) or not isinstance(out_dir, str) or name not in files:
        raise ValueError("Export is not recorded in the analysis manifest")
    root = Path(out_dir).resolve(strict=True)
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root):
        raise ValueError("Export escapes its recorded directory")
    entry = files[name]
    if not isinstance(entry, Mapping):
        raise ValueError("Invalid analysis export entry")
    # Nonblocking/no-follow open prevents a replaced FIFO or final symlink from
    # hanging the request or escaping containment between resolve and open.
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Analysis export is not a regular file")
        content = stream.read(MAX_EXPORT_BYTES + 1)
    if len(content) > MAX_EXPORT_BYTES:
        raise ValueError("Analysis export exceeds the download size limit")
    if hashlib.sha256(content).hexdigest() != entry.get("sha256"):
        raise ValueError("Export does not match its recorded sha256")
    return content


def read_csv_rows(export_manifest: Mapping[str, object], name: str) -> list[dict[str, str]]:
    """Read exactly the verified persisted CSV snapshot, never recompute analysis."""
    reader = csv.DictReader(io.StringIO(read_export_bytes(export_manifest, name).decode("utf-8")))
    rows: list[dict[str, str]] = []
    for row in reader:
        if len(rows) >= MAX_EXPORT_ROWS:
            raise ValueError("Analysis export exceeds the row limit")
        rows.append(row)
    return rows
