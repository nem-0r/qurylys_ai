#!/usr/bin/env python3
"""Architecture import check (finding #27): enforce the module boundaries of
docs/SYSTEM_ARCHITECTURE.md section 3 with ``ast`` (no imports are executed).

Run: ``make arch-check`` / ``uv run python scripts/check_imports.py`` (exit 1 on violations).

Three kinds of rules:

1. ``ALLOWED``: which top-level ``qurylys.*`` packages each package may import (lazy imports inside
   functions count too: a hidden dependency is still a dependency).
2. ``VENDOR``: which packages may import a third-party library (SDKs stay inside adapters).
3. ``KNOWN_CYCLES``: package-level import cycles that exist today and are justified; any new cycle
   fails the check.

Deliberate exceptions live in ``EXCEPTIONS`` with a reason. A stale exception (no longer needed)
also fails, so the list cannot rot.
"""

from __future__ import annotations

import ast
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
ROOT = "qurylys"

# package -> internal packages it may import. Anything else is a violation.
ALLOWED: dict[str, set[str]] = {
    "core": set(),  # settings, logging, heartbeat, errors: depends on nothing internal
    "db": {"core"},
    "storage": {"core"},
    "evaluation": {"core"},  # pure scoring; no I/O, no db
    "inference": {"core"},  # LLM providers + budget guard; ledger is a Protocol
    "extraction": {"core", "document_processing", "inference"},  # llm/ stage; rules/ is PURE
    "document_processing": {"core"},  # (+ extraction in pipeline.py, see EXCEPTIONS)
    "retrieval": {"core", "db", "inference", "storage", "document_processing"},
    "documents": {"core", "db", "storage", "jobs"},  # upload service enqueues via jobs.dispatch
    "validation": {"core", "db", "documents", "extraction"},
    "research": {"core", "db", "evaluation", "inference"},  # (+ jobs.celery_app in tasks.py)
    "jobs": {
        "core",
        "db",
        "storage",
        "document_processing",
        "documents",
        "extraction",
        "retrieval",
        "inference",
    },
    "agents": {"core", "db", "documents", "inference", "retrieval", "validation"},
    "packages": {"core", "db", "storage", "jobs"},
    "annotation": {"core", "db", "evaluation"},  # product labelling/gold/scoring; not research
    "projects": set(),
    "api": {
        "packages",
        "core",
        "db",
        "storage",
        "evaluation",
        "inference",
        "extraction",
        "document_processing",
        "retrieval",
        "documents",
        "validation",
        "research",
        "jobs",
        "agents",
        "annotation",
    },
}

# Sub-packages that must stay pure: dotted prefix -> internal prefixes they may import (besides
# themselves). No db, no I/O adapters, no vendor SDK (see VENDOR for the third-party side).
PURE: dict[str, tuple[str, ...]] = {
    "qurylys.extraction.rules": (
        "qurylys.extraction",
        "qurylys.document_processing.pdf",
        "qurylys.document_processing.tables",
        "qurylys.core",
    ),
    "qurylys.extraction.models": ("qurylys.extraction",),
    "qurylys.evaluation": ("qurylys.evaluation", "qurylys.core"),
}

# third-party top-level module -> packages allowed to import it ("*" = anywhere).
VENDOR: dict[str, set[str]] = {
    "fastapi": {"api"},
    "starlette": {"api"},
    "celery": {"jobs", "core"},  # core.logging installs the Celery signal hooks
    "kombu": {"jobs"},
    "qdrant_client": {"retrieval", "agents"},
    "openai": {"inference"},
    "anthropic": {"inference"},
    "ollama": {"inference"},
    "paddleocr": {"document_processing"},
    "langchain": {"agents"},
    "langchain_core": {"agents"},
    "langchain_openai": {"agents"},
    "langgraph": {"agents"},
    "sentence_transformers": {"retrieval"},
    "torch": {"retrieval"},
    "transformers": {"retrieval"},
    "pymupdf": {"document_processing", "documents", "jobs"},
    "fitz": {"document_processing", "documents", "jobs"},
    # DB access belongs to persistence/service layers, not to pure domain code.
    "sqlalchemy": {
        "packages",
        "core",
        "db",
        "documents",
        "validation",
        "research",
        "annotation",
        "jobs",
        "agents",
        "retrieval",
        "api",
    },
    "redis": {"api", "core"},
}

# Package-level import cycles over the *allowed* edges that exist today. Each needs a reason; new
# cycles fail the check. (The document_processing <-> extraction cycle is carried by an EXCEPTIONS
# entry instead, so it does not appear here.)
KNOWN_CYCLES: list[tuple[frozenset[str], str]] = [
    (
        frozenset({"documents", "jobs"}),
        "upload service enqueues through jobs.dispatch/state; jobs.service persists review "
        "state via documents. Fix: introduce a jobs port consumed by documents (follow-up).",
    ),
]

# (source module prefix, imported module/package prefix, reason). Both prefixes are dotted.
EXCEPTIONS: list[tuple[str, str, str]] = [
    (
        "qurylys.document_processing.pipeline",
        "qurylys.extraction",
        "the pipeline is the orchestrator that runs rule extraction (part of the known "
        "document_processing <-> extraction cycle). Fix: move the pdf/tables value types "
        "(TextBlock, BBox, ExtractedTable) to a shared package (follow-up)",
    ),
    (
        "qurylys.research.tasks",
        "qurylys.jobs.celery_app",
        "Celery task module must register on the shared app; routing/queues are configured there",
    ),
    (
        "qurylys.documents.service",
        "qurylys.api.schemas",
        "upload service builds the 202 response DTOs (JobOut, UploadAccepted). Fix: move them to "
        "documents/schemas.py (follow-up)",
    ),
    (
        "qurylys.extraction.llm.resolve",
        "qurylys.db",
        "provider resolution reads Project.allow_hosted_llm and opens a session; wiring glue "
        "that belongs in jobs (follow-up). extraction.rules stays pure",
    ),
    (
        "qurylys.extraction.llm.resolve",
        "qurylys.research.ledger",
        "lazy import of the DB ledger writer for the hosted budget guard (same follow-up)",
    ),
    (
        "qurylys.extraction.llm.resolve",
        "sqlalchemy",
        "session factory typing for the glue above (same follow-up)",
    ),
    (
        "qurylys.retrieval.indexing",
        "qurylys.jobs.isolation",
        "lazy import: page-text rendering runs PyMuPDF in the supervised child process. Fix: "
        "move isolation.py to core (follow-up)",
    ),
    (
        "qurylys.jobs.tasks",
        "qurylys.api.v1.reviews",
        "the review-start Celery task (lazy import) needs the process-level review runtime "
        "(checkpointer + budget-guarded chat provider) that the API module wires with research "
        "ledger glue agents may not import. Fix: move runtime wiring to a neutral module "
        "(follow-up)",
    ),
    (
        "qurylys.jobs.tasks",
        "qurylys.agents.review_graph",
        "the review-start Celery task (lazy import) runs the graph to its first interrupt "
        "(same follow-up)",
    ),
    (
        "qurylys.api.v1.reviews",
        "langgraph",
        "resume endpoint builds langgraph.types.Command. Fix: wrap in agents.review_graph "
        "(follow-up)",
    ),
]


@dataclass(frozen=True)
class Edge:
    src: str  # dotted module name of the importer
    dst: str  # dotted module name imported (qurylys.x.y or a third-party top-level)
    line: int
    path: Path


def _module_name(path: Path, src: Path) -> str:
    rel = path.relative_to(src).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _resolve_relative(module: str, is_pkg: bool, level: int, name: str | None) -> str:
    base = module.split(".")
    if not is_pkg:
        base = base[:-1]
    base = base[: len(base) - (level - 1)] if level > 1 else base
    return ".".join([*base, *([name] if name else [])])


def collect_edges(src: Path | None = None) -> list[Edge]:
    src = src or SRC
    edges: list[Edge] = []
    packages = {p.name for p in (src / ROOT).iterdir() if p.is_dir() and p.name != "__pycache__"}
    for path in sorted((src / ROOT).rglob("*.py")):
        module = _module_name(path, src)
        is_pkg = path.name == "__init__.py"
        for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
            targets: list[str] = []
            if isinstance(node, ast.Import):
                targets = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    mod = _resolve_relative(module, is_pkg, node.level, node.module)
                else:
                    mod = node.module or ""
                if mod == ROOT:  # `from qurylys import api`
                    targets = [f"{ROOT}.{a.name}" for a in node.names if a.name in packages]
                else:
                    targets = [mod]
            for t in targets:
                if t:
                    edges.append(Edge(module, t, getattr(node, "lineno", 0), path))
    return edges


def _where(e: Edge) -> str:
    try:
        return f"{e.path.relative_to(SRC.parent)}:{e.line}"
    except ValueError:
        return f"{e.path}:{e.line}"


def _pkg(module: str) -> str | None:
    parts = module.split(".")
    return parts[1] if parts[0] == ROOT and len(parts) > 1 else None


def _matches(name: str, prefix: str) -> bool:
    return name == prefix or name.startswith(prefix + ".")


def _sccs(graph: dict[str, set[str]]) -> list[set[str]]:
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on: set[str] = set()
    out: list[set[str]] = []
    counter = [0]

    def visit(v: str) -> None:
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)
        for w in graph.get(v, ()):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp: set[str] = set()
            while True:
                w = stack.pop()
                on.discard(w)
                comp.add(w)
                if w == v:
                    break
            if len(comp) > 1:
                out.append(comp)

    for v in list(graph):
        if v not in index:
            visit(v)
    return out


def check(edges: list[Edge]) -> tuple[list[str], list[str]]:
    """Return (violations, notes)."""
    violations: list[str] = []
    used: set[int] = set()

    def excepted(edge: Edge) -> bool:
        for i, (src, dst, _reason) in enumerate(EXCEPTIONS):
            if _matches(edge.src, src) and _matches(edge.dst, dst):
                used.add(i)
                return True
        return False

    graph: dict[str, set[str]] = defaultdict(set)
    for e in edges:
        for prefix, allowed_prefixes in PURE.items():
            if (
                _matches(e.src, prefix)
                and e.dst.startswith(f"{ROOT}.")
                and not any(_matches(e.dst, a) for a in allowed_prefixes)
                and not excepted(e)
            ):
                where = _where(e)
                violations.append(f"{where}: pure module '{e.src}' imports '{e.dst}'")
        sp = _pkg(e.src)
        if sp is None:
            continue
        dp = _pkg(e.dst)
        where = _where(e)
        if dp is not None and dp != sp:
            if sp not in ALLOWED:
                violations.append(f"{where}: unknown package '{sp}' (add it to ALLOWED)")
            elif dp not in ALLOWED[sp]:
                if not excepted(e):
                    violations.append(
                        f"{where}: '{e.src}' imports '{e.dst}' but package '{sp}' may not "
                        f"depend on '{dp}'"
                    )
            else:
                graph[sp].add(dp)  # cycle detection runs over the allowed edges only
        elif dp is None:
            top = e.dst.split(".")[0]
            allowed = VENDOR.get(top)
            if allowed is not None and sp not in allowed and not excepted(e):
                violations.append(
                    f"{where}: '{e.src}' imports third-party '{top}' which only "
                    f"{sorted(allowed)} may use"
                )

    known = {c for c, _ in KNOWN_CYCLES}
    found = {frozenset(c) for c in _sccs(graph)}
    for comp_set in found - known:
        violations.append(f"new package import cycle: {sorted(comp_set)}")
    for comp_set in known - found:
        violations.append(f"stale known cycle {sorted(comp_set)}: gone, remove it")
    for i, (src, dst, _) in enumerate(EXCEPTIONS):
        if i not in used:
            violations.append(f"stale exception ({src} -> {dst}): no such import any more, remove")
    notes = [f"known cycle {sorted(c)}: {why}" for c, why in KNOWN_CYCLES]
    notes += [f"exception {s} -> {d}: {why}" for s, d, why in EXCEPTIONS]
    return violations, notes


def main() -> int:
    verbose = "-v" in sys.argv[1:]
    edges = collect_edges()
    violations, notes = check(edges)
    if verbose:
        print("\n".join(notes))
    if violations:
        print(f"{len(violations)} architecture violation(s):", file=sys.stderr)
        for v in violations:
            print(f"  {v}", file=sys.stderr)
        return 1
    print(
        f"architecture OK: {len(edges)} imports, {len(EXCEPTIONS)} documented exceptions, "
        f"{len(KNOWN_CYCLES)} known cycles"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
