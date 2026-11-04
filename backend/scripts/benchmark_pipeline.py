"""End-to-end performance benchmark (real measurements only; nothing is estimated).

Run from backend/ with Postgres + Redis + Qdrant (norms collection) up:

    uv run python scripts/benchmark_pipeline.py --out ../docs/PERFORMANCE.json
    uv run python scripts/benchmark_pipeline.py --only pipeline,embed --reps 5

Sections (``--only``, comma separated, default all):
  pipeline    per-document pipeline, in-process vs subprocess isolation (fresh process per run)
  embed       E5 embedding throughput + query latency, mps vs cpu (fresh process per device)
  search      dense / sparse / hybrid latency against the live Qdrant ``norms`` collection
  api         uvicorn on a free port + Celery solo worker: HTTP latency, job end-to-end time,
              queue drain, project validation. Uses a THROWAWAY database ``qurylys_bench`` and
              Redis db 5; both are removed at the end. The dev database is never touched.
  research    research runner with a mock LLM on the 90-call synthetic pilot (throwaway DB)

Every sample is stored in the JSON output; the summary uses median and p95 (numpy linear
interpolation; with n < 20 the p95 is dominated by the slowest samples, treat it as a bound).
Child processes are used wherever peak RSS must be per run and not a running maximum.
Internal worker modes: ``--child {pipeline,embed,search,research}``.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import re
import resource
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
SYN = ROOT / "datasets" / "synthetic"
NORMS_EVAL = [ROOT / "datasets" / "norms" / "eval_queries.json",
              ROOT / "datasets" / "norms" / "eval_queries_heldout.json"]  # fmt: skip
PILOT_DIR = BACKEND / "tests" / "fixtures" / "research" / "synthetic_pilot_v1"
SELF = Path(__file__).resolve()

PIPELINE_DOCS = ["contract_ru", "contract_kk", "contract_mixed", "boq_ru_grid",
                 "boq_ru_borderless", "scan_ru", "scan_kk"]  # fmt: skip
E2E_DOCS = {"contract_ru": "contract", "boq_ru_grid": "boq", "scan_ru": "contract"}
API_PORT = 8011
BENCH_DB = "qurylys_bench"
BENCH_REDIS_DB = 5


# --------------------------------------------------------------------------- helpers


def summarize(xs: list[float]) -> dict[str, float]:
    import numpy as np

    if not xs:
        return {"n": 0}
    a = np.asarray(xs, dtype=float)
    return {
        "n": len(xs),
        "median": float(np.median(a)),
        "p95": float(np.percentile(a, 95)),
        "min": float(a.min()),
        "max": float(a.max()),
        "mean": float(a.mean()),
        "stdev": float(statistics.pstdev(xs)) if len(xs) > 1 else 0.0,
    }


def mb(nbytes: float) -> float:
    return round(nbytes / 1e6, 1)  # macOS ru_maxrss is bytes


def self_rss_mb() -> float:
    import psutil

    return mb(psutil.Process().memory_info().rss)


class TreeSampler:
    """Polls summed RSS of a process and all its descendants; keeps the peak."""

    def __init__(self, pid: int | None = None, interval: float = 0.02) -> None:
        import psutil

        self._proc = psutil.Process(pid or os.getpid())
        self._interval = interval
        self._stop = threading.Event()
        self.peak = 0
        self._t = threading.Thread(target=self._loop, daemon=True)

    def _sample(self) -> int:
        import psutil

        total = 0
        try:
            procs = [self._proc, *self._proc.children(recursive=True)]
        except psutil.Error:
            return 0
        for p in procs:
            with contextlib.suppress(psutil.Error):
                total += p.memory_info().rss
        return total

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.peak = max(self.peak, self._sample())
            time.sleep(self._interval)

    def __enter__(self) -> TreeSampler:
        self._t.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.peak = max(self.peak, self._sample())
        self._stop.set()
        self._t.join()

    @property
    def peak_mb(self) -> float:
        return mb(self.peak)


def sh(cmd: list[str], timeout: float = 30) -> str:
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        ).stdout.strip()
    except Exception as exc:  # environment capture must never abort a benchmark
        return f"<{type(exc).__name__}: {exc}>"


def redact(line: str) -> str:
    """Command lines can carry environment-style secrets (KEY=value): never store them."""
    line = re.sub(r"\b[A-Z][A-Z0-9_]{2,}=\S+", "<env>", line)
    return line[:110]


def other_processes() -> list[str]:
    out = sh(["ps", "-axo", "pid=,command="])
    pat = re.compile(r"uvicorn|celery|ollama|next |next-server|postgres|qdrant|vite")
    return [redact(ln.strip()) for ln in out.splitlines() if pat.search(ln)][:20]


def top_snapshot() -> dict[str, Any]:
    """Header (load, CPU, PhysMem) + top 8 processes by memory: who else is using the machine."""
    out = sh(["top", "-l", "1", "-o", "mem", "-n", "8", "-stats", "pid,command,cpu,mem"])
    lines = out.splitlines()
    return {
        "header": [ln for ln in lines if ln.startswith(("Load Avg", "CPU usage", "PhysMem"))],
        "top_mem": lines[-9:] if len(lines) >= 9 else lines,
        "swap": sh(["sysctl", "-n", "vm.swapusage"]),
    }


def environment() -> dict[str, Any]:
    import numpy

    env: dict[str, Any] = {
        "date": time.strftime("%Y-%m-%d %H:%M:%S %z"),
        "machine": sh(["sysctl", "-n", "hw.model"]),
        "cpu": sh(["sysctl", "-n", "machdep.cpu.brand_string"]),
        "cores_physical": sh(["sysctl", "-n", "hw.physicalcpu"]),
        "cores_logical": sh(["sysctl", "-n", "hw.logicalcpu"]),
        "ram_gb": round(int(sh(["sysctl", "-n", "hw.memsize"]) or 0) / 2**30, 2),
        "macos": platform.mac_ver()[0],
        "darwin": platform.release(),
        "python": sys.version.split()[0],
        "numpy": numpy.__version__,
        "tesseract": sh(["tesseract", "--version"]).splitlines()[:1],
        "docker_version": sh(["docker", "--version"]),
        "docker_cpus": sh(["docker", "info", "--format", "{{.NCPU}}"]),
        "docker_mem_bytes": sh(["docker", "info", "--format", "{{.MemTotal}}"]),
        "containers": sh(["docker", "ps", "--format", "{{.Names}} {{.Image}} {{.Status}}"]),
        "container_mem_limits": sh(
            ["docker", "stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}} {{.CPUPerc}}"]
        ),
        "top_start": top_snapshot(),
        # Only a count: command lines can leak paths and tokens of unrelated local projects.
        "other_dev_process_count": len(other_processes()),
    }
    for mod in ("torch", "sentence_transformers", "pymupdf", "qdrant_client", "celery", "fastapi",
                "uvicorn", "sqlalchemy", "psycopg"):  # fmt: skip
        try:
            env[mod] = __import__(mod).__version__
        except Exception:
            env[mod] = None
    try:
        import torch

        env["torch_mps_available"] = bool(torch.backends.mps.is_available())
    except Exception:
        pass
    return env


def child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    env["TOKENIZERS_PARALLELISM"] = "false"
    env.update(extra or {})
    return env


def run_child(mode: str, args: list[str], extra_env: dict[str, str] | None = None,
              timeout: float = 1800) -> dict[str, Any]:  # fmt: skip
    proc = subprocess.run(
        [sys.executable, str(SELF), "--child", mode, *args],
        capture_output=True, text=True, cwd=BACKEND, env=child_env(extra_env), timeout=timeout,
    )  # fmt: skip
    if proc.returncode != 0:
        raise RuntimeError(f"child {mode} {args} failed rc={proc.returncode}: {proc.stderr[-800:]}")
    last = [ln for ln in proc.stdout.splitlines() if ln.startswith("{")]
    if not last:
        raise RuntimeError(f"child {mode} produced no JSON: {proc.stdout[-400:]}")
    return json.loads(last[-1])


# --------------------------------------------------------------------------- 1. pipeline


def child_pipeline(doc: str) -> dict[str, Any]:
    """One document in this fresh process: untimed warm-up run, then one timed run. Isolation
    follows QURYLYS_PIPELINE_ISOLATION through the production ``get_runner()``."""
    from qurylys.core.config import get_settings
    from qurylys.jobs.runner import get_runner

    runner = get_runner()
    path = SYN / f"{doc}.pdf"
    base = self_rss_mb()
    t0 = time.perf_counter()
    runner.run(path, methods=("rule",))
    first_ms = (time.perf_counter() - t0) * 1000
    with TreeSampler() as tree:
        t0 = time.perf_counter()
        out = runner.run(path, methods=("rule",))
        wall_ms = (time.perf_counter() - t0) * 1000
    return {
        "doc": doc,
        "isolation": get_settings().pipeline_isolation,
        "wall_ms": wall_ms,
        "first_call_ms": first_ms,
        "stage_ms": dict(out.stage_timings),
        "stage_errors": out.stage_errors,
        "pages": out.page_count,
        "fields_found": sum(1 for f in out.fields if f.found),
        "fields_total": len(out.fields),
        "boq_lines": len(out.boq_lines),
        "methods": list(out.methods),
        "rss_baseline_mb": base,
        "rss_self_peak_mb": mb(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),
        "rss_children_peak_mb": mb(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss),
        "rss_tree_peak_mb": tree.peak_mb,
    }


def section_pipeline(reps: int) -> dict[str, Any]:
    res: dict[str, Any] = {"top": top_snapshot(), "docs": {}}
    for doc in PIPELINE_DOCS:
        res["docs"][doc] = {}
        for iso in (False, True):
            runs = []
            for i in range(reps):
                iso_env = {"QURYLYS_PIPELINE_ISOLATION": "true" if iso else "false"}
                runs.append(run_child("pipeline", [doc], iso_env))
                print(f"  pipeline {doc} isolation={iso} rep {i + 1}/{reps}: "
                      f"{runs[-1]['wall_ms']:.0f} ms", flush=True)  # fmt: skip
            stages = sorted({s for r in runs for s in r["stage_ms"]})
            res["docs"][doc]["isolated" if iso else "in_process"] = {
                "wall_ms": summarize([r["wall_ms"] for r in runs]),
                "first_call_ms": summarize([r["first_call_ms"] for r in runs]),
                "stage_ms": {
                    s: summarize([r["stage_ms"][s] for r in runs if s in r["stage_ms"]])
                    for s in stages
                },
                "rss_self_peak_mb": summarize([r["rss_self_peak_mb"] for r in runs]),
                "rss_children_peak_mb": summarize([r["rss_children_peak_mb"] for r in runs]),
                "rss_tree_peak_mb": summarize([r["rss_tree_peak_mb"] for r in runs]),
                "rss_baseline_mb": summarize([r["rss_baseline_mb"] for r in runs]),
                "pages": runs[0]["pages"],
                "fields_found": runs[0]["fields_found"],
                "fields_total": runs[0]["fields_total"],
                "boq_lines": runs[0]["boq_lines"],
                "stage_errors": runs[0]["stage_errors"],
                "samples": runs,
            }
    return res


# --------------------------------------------------------------------------- 2. embed / search


def _norm_chunks() -> list[Any]:
    from qurylys.retrieval.chunking import chunk_norm_pages

    chunks: list[Any] = []
    for path in sorted((ROOT / "var" / "norms").glob("*.json")):
        meta = json.loads(path.read_text("utf-8"))
        chunks += chunk_norm_pages(
            [(p["page_no"], p["text"]) for p in meta["pages"]],
            doc_id=meta["doc_id"],
            title=f"{meta['number']} {meta['title']}",
        )
    return chunks


def _queries(n: int = 50) -> tuple[list[str], int]:
    qs: list[str] = []
    for p in NORMS_EVAL:
        qs += [q["query"] for q in json.loads(p.read_text("utf-8"))["queries"]]
    distinct = len(qs)
    return [qs[i % distinct] for i in range(n)], distinct


def child_embed(device: str, reps: int) -> dict[str, Any]:
    import random

    from qurylys.retrieval.embedder import E5Embedder

    chunks = _norm_chunks()
    texts = [c.text for c in random.Random(0).sample(chunks, 128)]
    queries, distinct = _queries()
    out: dict[str, Any] = {"device": device, "passages": len(texts), "n_chunks_corpus": len(chunks)}
    rss0 = self_rss_mb()
    emb = E5Embedder(device=device, batch_size=8)
    t0 = time.perf_counter()
    emb.load()
    out["load_s"] = time.perf_counter() - t0
    out["rss_after_load_mb"] = self_rss_mb()
    out["rss_before_load_mb"] = rss0
    tok = emb._model.tokenizer  # type: ignore[union-attr]
    lens = [len(tok(t, add_special_tokens=True)["input_ids"]) for t in texts]
    out["passage_tokens"] = {**summarize([float(x) for x in lens]),
                             "truncated_at_512": sum(1 for x in lens if x > 512)}  # fmt: skip
    emb.embed_documents(texts[:8])  # warm-up (kernel compile / allocator)
    for bs in (8, 32):
        e = E5Embedder(device=device, batch_size=bs)
        e._model = emb._model
        e.device = emb.device
        thr = []
        for _ in range(reps):
            t0 = time.perf_counter()
            e.embed_documents(texts)
            thr.append(len(texts) / (time.perf_counter() - t0))
        out[f"throughput_passages_per_s_bs{bs}"] = {**summarize(thr), "samples": thr}
    lat = []
    for _ in range(reps):
        for q in queries:
            t0 = time.perf_counter()
            emb.embed_query(q)
            lat.append((time.perf_counter() - t0) * 1000)
    out["query_latency_ms"] = {**summarize(lat), "distinct_queries": distinct,
                               "calls": len(lat)}  # fmt: skip
    # Interactive pattern: queries are not back-to-back. Idle gaps between calls (device clocks
    # ramp down) are what a chat request actually sees.
    gap_res: dict[str, Any] = {}
    for gap_ms in (5, 20):
        lat = []
        for _ in range(reps):
            for q in queries:
                time.sleep(gap_ms / 1000)
                t0 = time.perf_counter()
                emb.embed_query(q)
                lat.append((time.perf_counter() - t0) * 1000)
        gap_res[f"idle_gap_{gap_ms}ms"] = summarize(lat)
    out["query_latency_with_idle_gap_ms"] = gap_res
    out["rss_peak_mb"] = mb(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return out


def child_search(reps: int) -> dict[str, Any]:
    from qurylys.retrieval.chunking import Corpus
    from qurylys.retrieval.embedder import E5Embedder
    from qurylys.retrieval.store import QdrantIndex

    queries, distinct = _queries()
    emb = E5Embedder()
    emb.load()
    vecs = [emb.embed_query(q) for q in queries]
    index = QdrantIndex(url="http://localhost:6333")
    out: dict[str, Any] = {
        "points": index.count(Corpus.NORMS),
        "embed_device": emb.device,
        "queries": len(queries),
        "distinct_queries": distinct,
        "limit": 5,
        "modes": {},
    }
    for mode in ("dense", "sparse", "hybrid"):
        for q, v in zip(queries, vecs, strict=True):  # warm-up pass
            index.search(Corpus.NORMS, v, limit=5, query_text=q, mode=mode)  # type: ignore[arg-type]
        lat: list[float] = []
        pass_means: list[float] = []
        for _ in range(reps):
            ps = []
            for q, v in zip(queries, vecs, strict=True):
                t0 = time.perf_counter()
                index.search(Corpus.NORMS, v, limit=5, query_text=q, mode=mode)  # type: ignore[arg-type]
                ps.append((time.perf_counter() - t0) * 1000)
            lat += ps
            pass_means.append(statistics.fmean(ps))
        out["modes"][mode] = {**summarize(lat), "pass_means_ms": pass_means}
    # user-visible latency: embed the query then search
    for mode in ("dense", "hybrid"):
        lat = []
        for _ in range(reps):
            for q in queries:
                t0 = time.perf_counter()
                v = emb.embed_query(q)
                index.search(Corpus.NORMS, v, limit=5, query_text=q, mode=mode)  # type: ignore[arg-type]
                lat.append((time.perf_counter() - t0) * 1000)
        out["modes"][f"embed+{mode}"] = summarize(lat)
    # hybrid breakdown: where do the ~2 sequential Qdrant round trips + Python work go?
    from qurylys.retrieval import bm25
    from qurylys.retrieval.store import DENSE, SPARSE, SearchHit

    bd: dict[str, list[float]] = {k: [] for k in (
        "dense_roundtrip_limit50_payload", "dense_roundtrip_limit5_payload",
        "dense_roundtrip_limit50_nopayload", "sparse_roundtrip_limit50_payload",
        "searchhit_build_100", "bm25_encode_query")}  # fmt: skip
    client = index._client
    for _ in range(reps):
        for q, v in zip(queries, vecs, strict=True):
            t0 = time.perf_counter()
            sv = index._sparse(bm25.encode_query(q))
            bd["bm25_encode_query"].append((time.perf_counter() - t0) * 1000)
            for key, query, using, lim, pay in (
                ("dense_roundtrip_limit50_payload", list(v), DENSE, 50, True),
                ("dense_roundtrip_limit5_payload", list(v), DENSE, 5, True),
                ("dense_roundtrip_limit50_nopayload", list(v), DENSE, 50, False),
                ("sparse_roundtrip_limit50_payload", sv, SPARSE, 50, True),
            ):
                t0 = time.perf_counter()
                r = client.query_points("norms", query=query, using=using, limit=lim,
                                        with_payload=pay)  # fmt: skip
                bd[key].append((time.perf_counter() - t0) * 1000)
                if key == "dense_roundtrip_limit50_payload":
                    dense_pts = r.points
                if key == "sparse_roundtrip_limit50_payload":
                    t0 = time.perf_counter()
                    _ = [SearchHit(id=str(p.id), score=p.score, **(p.payload or {}))
                         for p in [*dense_pts, *r.points]]  # fmt: skip
                    bd["searchhit_build_100"].append((time.perf_counter() - t0) * 1000)
    out["hybrid_breakdown_ms"] = {k: summarize(v) for k, v in bd.items()}
    # client-side RRF fusion cost alone
    from qurylys.retrieval.hybrid import rrf_fuse

    a = [str(i) for i in range(50)]
    b = [str(i) for i in range(25, 75)]
    fl = []
    for _ in range(2000):
        t0 = time.perf_counter()
        rrf_fuse([a, b])
        fl.append((time.perf_counter() - t0) * 1000)
    out["rrf_fuse_ms"] = summarize(fl)
    return out


def section_embed(reps: int) -> dict[str, Any]:
    res: dict[str, Any] = {"top": top_snapshot()}
    for device in ("mps", "cpu"):
        print(f"  embed device={device}", flush=True)
        res[device] = run_child("embed", [device, str(reps)])
    return res


def section_search(reps: int) -> dict[str, Any]:
    print("  search (dense / sparse / hybrid)", flush=True)
    return {"top": top_snapshot(), **run_child("search", [str(reps)])}


# --------------------------------------------------------------------------- 5. research


def child_research(reps: int) -> dict[str, Any]:
    """90-call synthetic pilot against a MockLlm (zero latency), runner overhead only."""
    from sqlalchemy import create_engine, event, text
    from sqlalchemy.orm import sessionmaker

    import qurylys.db.models  # noqa: F401  (full metadata)
    from qurylys.core.config import get_settings
    from qurylys.inference.base import ModelConfig, StructuredRequest
    from qurylys.inference.mock import MockLlm
    from qurylys.research import experiments as svc
    from qurylys.research.dataset import freeze_dataset, import_dataset
    from qurylys.research.ledger import DbLedgerWriter
    from qurylys.research.runner import RunnerSettings, execute_run

    engine = create_engine(get_settings().database_url, pool_pre_ping=True)
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    tables = ("analysis_run, field_score, llm_call_ledger, model_call, experiment_run,"
              " experiment_config, gold_label, gold_line, sample_variant, research_sample,"
              " research_dataset, glossary_term, glossary")  # fmt: skip
    template = {k: {"system": f"Extract {k}.", "user": "JSON only.\n{document_text}"}
                for k in ("contract", "boq")}  # fmt: skip
    schema = {"contract": {"type": "object"}, "boq": {"type": "object"}}
    params = {"temperature": 0.0, "top_p": 1.0, "max_output_tokens": 2048,
              "retry": {"max_attempts": 3, "backoff_base_s": 1.0}}  # fmt: skip

    stmt_count = {"n": 0}

    @event.listens_for(engine, "before_cursor_execute")
    def _count(*_a: Any) -> None:
        stmt_count["n"] += 1

    class Timed:
        """Bound MockLlm; records start/end of every provider call."""

        def __init__(self, cfg: ModelConfig, log: list[tuple[float, float, int]]) -> None:
            self._cfg, self._log = cfg, log
            self._inner = MockLlm(cfg, default={"contract_number": "X"})

        @property
        def config(self) -> ModelConfig:
            return self._cfg

        @property
        def is_hosted(self) -> bool:
            return False

        def complete_structured(self, request: StructuredRequest) -> Any:
            s0 = stmt_count["n"]
            t0 = time.perf_counter()
            r = self._inner.complete_structured(request)
            self._log.append((t0, time.perf_counter(), s0))
            return r

    runs = []
    for rep in range(reps):
        with engine.begin() as conn:
            conn.execute(text("SET LOCAL session_replication_role = replica"))
            conn.execute(text(f"TRUNCATE {tables} CASCADE"))
        with sf.begin() as s:
            ds = import_dataset(s, PILOT_DIR)
            freeze_dataset(s, ds.id)
            ds_id = ds.id
        with sf.begin() as s:
            cfg_id = svc.create_config(
                s, name=f"bench-{rep}", prompt_version="v1", provider="mock", model_id="mock-1",
                prompt_template_text=template, output_schema=schema, params=params,
            ).id  # fmt: skip
        with sf.begin() as s:
            run = svc.create_run(s, cfg_id, ds_id, "pilot")
            run_id, planned = run.id, run.planned_calls
        log: list[tuple[float, float, int]] = []
        stmt_count["n"] = 0
        t0 = time.perf_counter()
        summary = execute_run(
            sf, run_id, provider_factory=lambda c, _l=log: Timed(c, _l),
            ledger=DbLedgerWriter(sf), settings=RunnerSettings(sleep=lambda _s: None),
        )  # fmt: skip
        total = time.perf_counter() - t0
        provider_s = sum(b - a for a, b, _ in log)
        # DB work between provider calls (commit of call i + status/claim/bump of call i+1)
        gaps = [(log[i + 1][0] - log[i][1]) * 1000 for i in range(len(log) - 1)]
        runs.append({
            "planned": planned, "executed": summary.executed, "status": summary.status,
            "total_s": total, "calls_per_s": summary.executed / total,
            "provider_s": provider_s,
            "db_overhead_ms_per_call": (total - provider_s) * 1000 / max(summary.executed, 1),
            "gap_ms": gaps, "sql_statements": stmt_count["n"],
            "sql_per_call": stmt_count["n"] / max(summary.executed, 1),
        })  # fmt: skip
        print(f"  research rep {rep + 1}/{reps}: {runs[-1]['calls_per_s']:.1f} calls/s", flush=True)
    all_gaps = [g for r in runs for g in r["gap_ms"]]
    return {
        "planned_calls": runs[0]["planned"],
        "calls_per_s": summarize([r["calls_per_s"] for r in runs]),
        "total_s": summarize([r["total_s"] for r in runs]),
        "db_overhead_ms_per_call": summarize([r["db_overhead_ms_per_call"] for r in runs]),
        "inter_call_gap_ms": summarize(all_gaps),
        "sql_per_call": runs[0]["sql_per_call"],
        "provider_s_total": summarize([r["provider_s"] for r in runs]),
        "statuses": sorted({r["status"] for r in runs}),
        "runs": [{k: v for k, v in r.items() if k != "gap_ms"} for r in runs],
    }


# --------------------------------------------------------------------------- 3/4. api


def _admin_engine() -> Any:
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    sys.path.insert(0, str(BACKEND / "src"))
    from qurylys.core.config import get_settings

    base = make_url(get_settings().database_url)
    return base, create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")


def bench_db_url() -> str:
    base, _ = _admin_engine()
    return base.set(database=BENCH_DB).render_as_string(hide_password=False)


def create_bench_db() -> None:
    from sqlalchemy import text

    _, admin = _admin_engine()
    with admin.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {BENCH_DB} WITH (FORCE)"))
        c.execute(text(f"CREATE DATABASE {BENCH_DB}"))
    admin.dispose()
    env = child_env({"QURYLYS_DATABASE_URL": bench_db_url()})
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env,
                   check=True, capture_output=True)  # fmt: skip


def drop_bench_db() -> None:
    from sqlalchemy import text

    with contextlib.suppress(Exception):
        _, admin = _admin_engine()
        with admin.connect() as c:
            c.execute(text(f"DROP DATABASE IF EXISTS {BENCH_DB} WITH (FORCE)"))
        admin.dispose()


def section_inspect(reps: int) -> dict[str, Any]:
    """Upload-time PDF inspection: in-process call vs the isolated child the API spawns per
    upload (``documents.service._inspect_pdf``). Explains most of the POST upload latency."""
    from qurylys.documents.inspect import inspect_pdf
    from qurylys.jobs.isolation import run_isolated

    out: dict[str, Any] = {}
    n = max(reps * 4, 20)
    for doc in ("contract_ru", "boq_ru_grid"):
        path = str(SYN / f"{doc}.pdf")
        inspect_pdf(path)  # warm
        a, b = [], []
        for _ in range(n):
            t0 = time.perf_counter()
            inspect_pdf(path)
            a.append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter()
            run_isolated("inspect", path, memory_mb=1024, cpu_s=30, wall_timeout_s=30)
            b.append((time.perf_counter() - t0) * 1000)
        out[doc] = {"in_process_ms": summarize(a), "isolated_ms": summarize(b)}
    return out


def section_research(reps: int) -> dict[str, Any]:
    create_bench_db()
    try:
        env = {"QURYLYS_DATABASE_URL": bench_db_url()}
        return {"top": top_snapshot(), **run_child("research", [str(reps)], env)}
    finally:
        drop_bench_db()


class Proc:
    def __init__(self, name: str, cmd: list[str], env: dict[str, str], log: Path) -> None:
        self.name, self.log = name, log
        self._fh = open(log, "wb")  # noqa: SIM115
        self.p = subprocess.Popen(cmd, cwd=BACKEND, env=env, stdout=self._fh,
                                  stderr=subprocess.STDOUT, start_new_session=True)  # fmt: skip

    def stop(self) -> None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(self.p.pid, signal.SIGTERM)
        try:
            self.p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(self.p.pid, signal.SIGKILL)
            self.p.wait()
        self._fh.close()

    def log_text(self) -> str:
        return self.log.read_text(errors="replace") if self.log.exists() else ""


TERMINAL = {"COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED"}


def section_api(reps: int) -> dict[str, Any]:
    import httpx

    workdir = Path(tempfile.mkdtemp(prefix="qurylys-bench-"))
    storage = workdir / "storage"
    base_env = {
        "QURYLYS_DATABASE_URL": bench_db_url(),
        "QURYLYS_REDIS_URL": f"redis://localhost:6379/{BENCH_REDIS_DB}",
        "QURYLYS_STORAGE_ROOT": str(storage),
    }
    res: dict[str, Any] = {"port": API_PORT, "top": top_snapshot(), "http_ms": {}, "e2e": {}}
    procs: list[Proc] = []
    create_bench_db()
    url = f"http://127.0.0.1:{API_PORT}"
    api_env = child_env({**base_env, "QURYLYS_PIPELINE_ISOLATION": "true"})

    def start_worker(isolation: bool) -> Proc:
        env = child_env({**base_env, "QURYLYS_PIPELINE_ISOLATION": str(isolation).lower()})
        t0 = time.perf_counter()
        w = Proc("worker", [sys.executable, "-m", "celery", "-A", "qurylys.jobs.celery_app",
                            "worker", "--pool=solo", "--loglevel=info", "--without-gossip",
                            "--without-mingle", "--without-heartbeat"],
                 env, workdir / f"worker-{isolation}.log")  # fmt: skip
        procs.append(w)
        while "ready." not in w.log_text():
            if w.p.poll() is not None:
                raise RuntimeError("worker died: " + w.log_text()[-800:])
            if time.perf_counter() - t0 > 120:
                raise RuntimeError("worker not ready in 120 s")
            time.sleep(0.2)
        w.ready_s = time.perf_counter() - t0  # type: ignore[attr-defined]
        return w

    def create_project(c: httpx.Client, i: int) -> str:
        r = c.post("/api/v1/projects", json={"name": f"bench-{time.time_ns()}-{i}"})
        r.raise_for_status()
        return str(r.json()["id"])

    def upload(c: httpx.Client, pid: str, doc: str, kind: str) -> dict[str, Any]:
        data = (SYN / f"{doc}.pdf").read_bytes()
        r = c.post(f"/api/v1/projects/{pid}/documents", data={"doc_type": kind},
                   files={"file": (f"{doc}.pdf", data, "application/pdf")})  # fmt: skip
        r.raise_for_status()
        return r.json()  # type: ignore[no-any-return]

    def wait_job(c: httpx.Client, job_id: str, timeout: float = 600) -> dict[str, Any]:
        t0 = time.perf_counter()
        while True:
            j = c.get(f"/api/v1/jobs/{job_id}").json()
            if j["status"] in TERMINAL:
                return j  # type: ignore[no-any-return]
            if time.perf_counter() - t0 > timeout:
                raise TimeoutError(f"job {job_id} stuck in {j['status']}")
            time.sleep(0.05)

    def timed(fn: Any, n: int) -> list[float]:
        out = []
        for _ in range(n):
            t0 = time.perf_counter()
            fn()
            out.append((time.perf_counter() - t0) * 1000)
        return out

    try:
        api = Proc("api", [sys.executable, "-m", "uvicorn", "qurylys.api.main:app",
                           "--port", str(API_PORT), "--log-level", "warning"],
                   api_env, workdir / "api.log")  # fmt: skip
        procs.append(api)
        with httpx.Client(base_url=url, timeout=120) as c:
            t0 = time.perf_counter()
            while True:
                try:
                    if c.get("/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                if api.p.poll() is not None or time.perf_counter() - t0 > 60:
                    raise RuntimeError("api failed to start: " + api.log_text()[-800:])
                time.sleep(0.1)
            res["api_boot_s"] = time.perf_counter() - t0
            n = max(reps, 20)  # spec: 20 sequential requests per endpoint
            for _ in range(3):  # warm-up: connection pool, ORM mapper, JIT-ish first-call costs
                c.get("/health/ready")
            res["http_ms"]["GET /health"] = summarize(timed(lambda: c.get("/health"), n))
            ready = timed(lambda: c.get("/health/ready").raise_for_status(), n)
            res["http_ms"]["GET /health/ready"] = summarize(ready)
            pids: list[str] = []
            created = []
            for i in range(n):
                t0 = time.perf_counter()
                pids.append(create_project(c, i))
                created.append((time.perf_counter() - t0) * 1000)
            res["http_ms"]["POST project"] = summarize(created)
            ups, docs, jobs = [], [], []
            for pid in pids:  # worker is NOT running: this is pure request cost
                t0 = time.perf_counter()
                body = upload(c, pid, "contract_ru", "contract")
                ups.append((time.perf_counter() - t0) * 1000)
                docs.append(body["document_id"])
                jobs.append(body["job_id"])
            res["http_ms"]["POST upload (contract_ru.pdf)"] = summarize(ups)
            res["http_ms"]["POST upload samples"] = ups
            res["api_rss_mb_after_http"] = self_tree_rss(api.p.pid)

            # ---- worker with isolation: drain the 20 queued jobs, then e2e + validation
            print("  api: starting worker (isolation=true), draining queue", flush=True)
            w = start_worker(True)
            res["worker_boot_s"] = w.ready_s  # type: ignore[attr-defined]
            t_drain = time.perf_counter()
            with TreeSampler(w.p.pid) as ws:
                finals = [wait_job(c, j) for j in jobs]
            drain = time.perf_counter() - t_drain
            res["queue_drain"] = {
                "jobs": len(jobs), "doc": "contract_ru", "isolation": True, "seconds": drain,
                "jobs_per_s": len(jobs) / drain, "statuses": sorted({j["status"] for j in finals}),
                "worker_tree_rss_peak_mb": ws.peak_mb,
            }  # fmt: skip
            res["http_ms"]["GET fields (contract_ru, processed)"] = summarize(
                timed(lambda: c.get(f"/api/v1/documents/{docs[0]}/fields").raise_for_status(), n)
            )
            fields_body = c.get(f"/api/v1/documents/{docs[0]}/fields")
            res["fields_response_bytes"] = len(fields_body.content)

            def e2e(iso: bool, key: str) -> None:
                out: dict[str, Any] = {}
                for doc, kind in E2E_DOCS.items():
                    ts, stage_samples, statuses = [], [], []
                    with TreeSampler(procs[-1].p.pid) as ws2:
                        for i in range(reps):
                            pid = create_project(c, i)
                            t0 = time.perf_counter()
                            body = upload(c, pid, doc, kind)
                            j = wait_job(c, body["job_id"])
                            ts.append((time.perf_counter() - t0) * 1000)
                            stage_samples.append(j.get("stage_timings") or {})
                            statuses.append(j["status"])
                            print(f"  e2e iso={iso} {doc} {i + 1}/{reps}: {ts[-1]:.0f} ms "
                                  f"{j['status']}", flush=True)  # fmt: skip
                    stages = sorted({s for d in stage_samples for s in d})
                    out[doc] = {
                        "upload_to_terminal_ms": summarize(ts), "samples_ms": ts,
                        "statuses": statuses, "worker_tree_rss_peak_mb": ws2.peak_mb,
                        "job_stage_ms": {s: summarize([float(d[s]) for d in stage_samples
                                                       if s in d]) for s in stages},
                    }  # fmt: skip
                res["e2e"][key] = out

            e2e(True, "isolation_true")

            # ---- validation: project with contract + BoQ
            val_first, val_repeat, val_info = [], [], []
            for i in range(reps):
                pid = create_project(c, i)
                a = upload(c, pid, "contract_ru", "contract")
                b = upload(c, pid, "boq_ru_arith_error", "boq")
                for jid in (a["job_id"], b["job_id"]):
                    wait_job(c, jid)
                for k in range(3):
                    t0 = time.perf_counter()
                    r = c.post(f"/api/v1/projects/{pid}/validate")
                    ms = (time.perf_counter() - t0) * 1000
                    r.raise_for_status()
                    (val_first if k == 0 else val_repeat).append(ms)
                    if k == 0:
                        body = r.json()
                        val_info.append({k2: body.get(k2) for k2 in body
                                         if k2 in ("status", "finding_count", "counts",
                                                   "findings_total", "rules_version")})  # fmt: skip
                if i == 0:
                    fr = c.get(f"/api/v1/projects/{pid}/findings")
                    res["validation_findings_response_bytes"] = len(fr.content)
                    res["validation_findings_count"] = len(fr.json().get("items", []))
                    res["validation_boq_lines"] = sum(
                        len(c.get(f"/api/v1/documents/{d}/boq-lines").json().get("lines", []))
                        for d in (b["document_id"],)
                    )
            res["validation"] = {
                "inputs": "contract_ru.pdf + boq_ru_arith_error.pdf (both COMPLETED)",
                "first_run_ms": summarize(val_first), "first_run_samples_ms": val_first,
                "repeat_run_ms": summarize(val_repeat), "repeat_run_samples_ms": val_repeat,
                "first_run_response": val_info[:1],
            }  # fmt: skip
            w.stop()
            procs.remove(w)

            print("  api: restarting worker (isolation=false)", flush=True)
            w = start_worker(False)
            res["worker_boot_s_noniso"] = w.ready_s  # type: ignore[attr-defined]
            e2e(False, "isolation_false")
            res["api_rss_mb_end"] = self_tree_rss(api.p.pid)
        res["worker_log_errors"] = [ln for ln in w.log_text().splitlines()
                                    if "ERROR" in ln or "Traceback" in ln][:10]  # fmt: skip
        res["api_log_errors"] = [ln for ln in api.log_text().splitlines()
                                 if "ERROR" in ln or "Traceback" in ln][:10]  # fmt: skip
        return res
    finally:
        for p in reversed(procs):
            with contextlib.suppress(Exception):
                p.stop()
        with contextlib.suppress(Exception):
            import redis

            redis.Redis.from_url(base_env["QURYLYS_REDIS_URL"]).flushdb()
        drop_bench_db()
        shutil.rmtree(workdir, ignore_errors=True)


def self_tree_rss(pid: int) -> float:
    s = TreeSampler(pid)
    return mb(s._sample())


# --------------------------------------------------------------------------- main


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "PERFORMANCE.json")
    ap.add_argument("--reps", type=int, default=5, help="repetitions per measurement (>= 5)")
    ap.add_argument("--only", default="pipeline,embed,search,inspect,api,research")
    ap.add_argument("--child", choices=["pipeline", "embed", "search", "research"])
    ap.add_argument("rest", nargs="*")
    args = ap.parse_args()

    if args.child:
        a = args.rest
        fn = {
            "pipeline": lambda: child_pipeline(a[0]),
            "embed": lambda: child_embed(a[0], int(a[1])),
            "search": lambda: child_search(int(a[0])),
            "research": lambda: child_research(int(a[0])),
        }[args.child]
        print(json.dumps(fn(), default=str))
        return

    sys.path.insert(0, str(BACKEND / "src"))
    wanted = [s.strip() for s in args.only.split(",") if s.strip()]
    result: dict[str, Any] = {}
    if args.out.exists():  # resume: keep sections not re-run
        with contextlib.suppress(Exception):
            result = json.loads(args.out.read_text())
    if "environment" not in result or "pipeline" in wanted:
        result["environment"] = environment()  # first (full) run defines the environment
    result["reps"] = args.reps
    sections = {
        "pipeline": section_pipeline, "embed": section_embed, "search": section_search,
        "api": section_api, "research": section_research, "inspect": section_inspect,
    }  # fmt: skip
    for name in wanted:
        print(f"== {name}", flush=True)
        t0 = time.perf_counter()
        result[name] = sections[name](args.reps)
        result[name]["section_wall_s"] = time.perf_counter() - t0
        result["top_end"] = top_snapshot()
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, default=str, ensure_ascii=False))
        print(f"   wrote {args.out}", flush=True)


if __name__ == "__main__":
    main()
