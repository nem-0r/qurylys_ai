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
import json
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path

from qurylys.evaluation.aggregate import AnalysisResult, ErrorCategoryRow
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


def write_csv(path: Path, filename: str, rows: Sequence[object]) -> int:
    """Write ``rows`` (dataclass instances) under the header of ``filename``; returns count."""
    columns = COLUMNS[filename]
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(columns)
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
    counts = {name: write_csv(out_dir / name, name, rows) for name, rows in tables.items()}
    manifest: dict[str, object] = {
        "analysis_kind": analysis_kind,
        "label": "PILOT - not confirmatory" if analysis_kind == "pilot" else "FINAL",
        "freeze_manifest": dict(freeze_manifest),
        "analysis_code_commit": analysis_code_commit,
        "analysis_plan_sha256": sha256_file(analysis_plan_path),
        "generated_at": generated_at,
        "row_counts": counts,
        "versions": {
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


def read_csv_rows(export_manifest: Mapping[str, object], name: str) -> list[dict[str, str]]:
    """Rows of an exported CSV recorded in an analysis_run ``export_manifest``.

    The file's SHA-256 must equal the recorded one: what is served is exactly what was
    exported (ValueError otherwise; OSError if the file is gone)."""
    files = export_manifest.get("files")
    out_dir = export_manifest.get("out_dir")
    if not isinstance(files, Mapping) or not isinstance(out_dir, str) or name not in files:
        raise ValueError(f"{name} is not recorded in the analysis manifest")
    entry = files[name]
    path = Path(out_dir) / name
    if not isinstance(entry, Mapping) or sha256_file(path) != entry.get("sha256"):
        raise ValueError(f"{name} does not match its recorded sha256")
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))
