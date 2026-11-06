"""Selection coverage rule (RESEARCH_DESIGN 4.1): projects and templates per doc type.

Minimums are fixed by the protocol (>= 3 distinct projects over the set, >= 2 distinct templates
per doc type). The caps (<= 5 excerpts per project and <= 10 per template, per doc type) are
the owner-confirmed selection rule defaults and can be set in the dataset manifest.
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

MIN_PROJECTS = 3
MIN_TEMPLATES_PER_DOC_TYPE = 2


class CoverageRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_per_project: int = Field(default=5, ge=1)
    max_per_template: int = Field(default=10, ge=1)


@dataclass(frozen=True)
class SampleCoverage:
    ref: str
    doc_type: str
    source_project: str | None
    template_id: str | None


def _blank(value: str | None) -> bool:
    return value is None or not value.strip()


def coverage_issues(
    samples: Sequence[SampleCoverage], rules: CoverageRules | None = None
) -> list[tuple[str, str, str | None]]:
    """(code, message, sample_ref) for a final-set coverage violation."""
    rules = rules or CoverageRules()
    out: list[tuple[str, str, str | None]] = []
    for s in samples:
        if _blank(s.source_project):
            out.append(("missing_source_project", "source_project is empty", s.ref))
        if _blank(s.template_id):
            out.append(("missing_template_id", "template_id is empty", s.ref))
    projects = {s.source_project for s in samples if not _blank(s.source_project)}
    if len(projects) < MIN_PROJECTS:
        out.append(
            (
                "too_few_projects",
                f"{len(projects)} distinct source_project values, need >= {MIN_PROJECTS}",
                None,
            )
        )
    for doc_type in sorted({s.doc_type for s in samples}):
        group = [s for s in samples if s.doc_type == doc_type]
        templates = Counter(s.template_id for s in group if not _blank(s.template_id))
        if len(templates) < MIN_TEMPLATES_PER_DOC_TYPE:
            out.append(
                (
                    "too_few_templates",
                    f"{doc_type}: {len(templates)} distinct template_id values, "
                    f"need >= {MIN_TEMPLATES_PER_DOC_TYPE}",
                    None,
                )
            )
        per_project = Counter(s.source_project for s in group if not _blank(s.source_project))
        for proj, n in sorted(per_project.items(), key=str):
            if n > rules.max_per_project:
                out.append(
                    (
                        "project_cap_exceeded",
                        f"{doc_type}: project {proj!r} has {n} excerpts, "
                        f"cap {rules.max_per_project}",
                        None,
                    )
                )
        for tpl, n in sorted(templates.items(), key=str):
            if n > rules.max_per_template:
                out.append(
                    (
                        "template_cap_exceeded",
                        f"{doc_type}: template {tpl!r} has {n} excerpts, "
                        f"cap {rules.max_per_template}",
                        None,
                    )
                )
    return out


def coverage_rows(samples: Iterable[SampleCoverage]) -> list[dict[str, Any]]:
    """Counts per (doc_type, source_project, template_id), sorted; blanks shown as ''."""
    counts = Counter((s.doc_type, s.source_project or "", s.template_id or "") for s in samples)
    return [
        {"doc_type": d, "source_project": p, "template_id": t, "n": n}
        for (d, p, t), n in sorted(counts.items())
    ]


def format_coverage_table(rows: Sequence[dict[str, Any]]) -> str:
    """Plain-text table: projects x templates for each doc type."""
    lines: list[str] = []
    for doc_type in sorted({r["doc_type"] for r in rows}):
        sub = [r for r in rows if r["doc_type"] == doc_type]
        projects = sorted({r["source_project"] for r in sub})
        templates = sorted({r["template_id"] for r in sub})
        cell = {(r["source_project"], r["template_id"]): r["n"] for r in sub}
        width = max([len("project")] + [len(p or "-") for p in projects])
        lines.append(f"coverage [{doc_type}] (rows: source_project, columns: template_id)")
        lines.append(
            "project".ljust(width) + " | " + " | ".join((t or "-") for t in templates) + " | total"
        )
        for p in projects:
            counts = [cell.get((p, t), 0) for t in templates]
            lines.append(
                (p or "-").ljust(width)
                + " | "
                + " | ".join(
                    str(c).rjust(len(t or "-")) for c, t in zip(counts, templates, strict=True)
                )
                + f" | {sum(counts)}"
            )
        tot = [sum(cell.get((p, t), 0) for p in projects) for t in templates]
        lines.append(
            "total".ljust(width)
            + " | "
            + " | ".join(str(c).rjust(len(t or "-")) for c, t in zip(tot, templates, strict=True))
            + f" | {sum(tot)}"
        )
        lines.append("")
    return "\n".join(lines)
