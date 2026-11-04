"""Upload-inspection worker pool: reuse, limits, recycling, concurrency; onnxruntime avoidance."""

from __future__ import annotations

import subprocess
import sys
import textwrap
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
import pytest

from qurylys.jobs import isolation
from qurylys.jobs.isolation import IsolationError, run_isolated

WORKER_DIR = Path(isolation.__file__).resolve().parent
SYN = Path(__file__).resolve().parents[3] / "datasets" / "synthetic"


@pytest.fixture(autouse=True)
def clean_pool() -> Iterator[None]:
    isolation.shutdown_inspect_workers()
    yield
    isolation.shutdown_inspect_workers()


def make_pdf(path: Path, pages: int = 1) -> Path:
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    for i in range(pages):
        doc.new_page().insert_text((72, 100), f"page {i}")
    doc.save(str(path))
    return path


def inspect(path: Path, wall: float = 60.0, cpu: int = 30) -> dict[str, object]:
    res = run_isolated("inspect", path, memory_mb=2048, cpu_s=cpu, wall_timeout_s=wall)
    assert isinstance(res, dict)
    return res


def stub_worker(tmp_path: Path, body: str) -> Path:
    script = tmp_path / "stub_worker.py"
    script.write_text(
        "import sys\n"
        f"sys.path.insert(0, {str(WORKER_DIR)!r})\n"
        "import inspect_worker as w\n"
        f"{textwrap.dedent(body)}\n"
        "raise SystemExit(w.main())\n"
    )
    return script


def test_worker_is_reused_across_uploads(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "a.pdf", 3)
    assert inspect(pdf) == {"encrypted": False, "page_count": 3}
    first = isolation._idle[0].proc.pid
    assert inspect(pdf) == {"encrypted": False, "page_count": 3}
    assert [w.proc.pid for w in isolation._idle] == [first]


def test_reused_call_is_much_cheaper_than_a_fresh_child(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "a.pdf")
    inspect(pdf)
    t = time.perf_counter()
    for _ in range(10):
        inspect(pdf)
    assert (time.perf_counter() - t) / 10 < 0.05  # fresh interpreter + import is ~250 ms


def test_recycled_after_max_tasks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(isolation, "MAX_TASKS_PER_WORKER", 2)
    pdf = make_pdf(tmp_path / "a.pdf")
    inspect(pdf)
    first = isolation._idle[0]
    inspect(pdf)
    assert first.proc.poll() is not None and not isolation._idle  # retired after 2 tasks
    inspect(pdf)
    assert isolation._idle[0].proc.pid != first.proc.pid


def test_recycled_after_error_and_next_call_works(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "a.pdf", 2)
    inspect(pdf)
    victim = isolation._idle[0]
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.4\nnot really a pdf")
    with pytest.raises(RuntimeError, match="child_exception"):
        inspect(bad)
    assert victim.proc.poll() is not None and not isolation._idle
    assert inspect(pdf) == {"encrypted": False, "page_count": 2}


def test_encrypted_pdf_is_reported(tmp_path: Path) -> None:
    enc = tmp_path / "enc.pdf"
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    doc.new_page()
    doc.save(str(enc), encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="u")
    assert inspect(enc) == {"encrypted": True, "page_count": 0}


def test_wall_timeout_kills_a_hung_worker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script = stub_worker(tmp_path, "import time\nw.inspect = lambda p: time.sleep(600)")
    monkeypatch.setattr(isolation, "_WORKER_SCRIPT", script)
    pdf = make_pdf(tmp_path / "a.pdf")
    seen: list[isolation._Worker] = []
    orig = isolation._acquire_worker
    monkeypatch.setattr(isolation, "_acquire_worker", lambda m: seen.append(orig(m)) or seen[-1])
    t = time.monotonic()
    with pytest.raises(IsolationError) as ei:
        inspect(pdf, wall=1.0)
    assert ei.value.kind == "timeout" and time.monotonic() - t < 10
    assert seen[0].proc.poll() is not None and not isolation._idle


def test_cpu_limit_kills_a_spinning_worker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script = stub_worker(tmp_path, "def spin(p):\n    while True:\n        pass\nw.inspect = spin")
    monkeypatch.setattr(isolation, "_WORKER_SCRIPT", script)
    pdf = make_pdf(tmp_path / "a.pdf")
    t = time.monotonic()
    with pytest.raises(IsolationError) as ei:
        inspect(pdf, wall=60.0, cpu=1)  # CPU limit (not the wall clock) must fire first
    assert ei.value.kind == "cpu" and time.monotonic() - t < 20
    assert not isolation._idle


def test_crash_is_reported_and_pool_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = stub_worker(
        tmp_path, "import os, signal\nw.inspect = lambda p: os.kill(os.getpid(), signal.SIGSEGV)"
    )
    pdf = make_pdf(tmp_path / "a.pdf")
    with monkeypatch.context() as m:
        m.setattr(isolation, "_WORKER_SCRIPT", script)
        with pytest.raises(IsolationError) as ei:
            inspect(pdf)
        assert ei.value.kind == "crashed"
    assert inspect(pdf) == {"encrypted": False, "page_count": 1}


def test_cancel_kills_and_discards_worker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script = stub_worker(tmp_path, "import time\nw.inspect = lambda p: time.sleep(600)")
    monkeypatch.setattr(isolation, "_WORKER_SCRIPT", script)
    from qurylys.document_processing.cancel import PipelineCancelled

    with pytest.raises(PipelineCancelled):
        run_isolated(
            "inspect",
            make_pdf(tmp_path / "a.pdf"),
            memory_mb=2048,
            cpu_s=30,
            wall_timeout_s=60,
            cancel_check=lambda: True,
        )
    assert not isolation._idle


def test_concurrent_uploads_are_safe(tmp_path: Path) -> None:
    pdfs = {n: make_pdf(tmp_path / f"p{n}.pdf", n) for n in range(1, 9)}

    def work(i: int) -> tuple[int, object]:
        n = (i % 8) + 1
        return n, inspect(pdfs[n])["page_count"]

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(work, range(64)))
    assert all(n == got for n, got in results)  # no cross-talk between concurrent callers
    assert len(isolation._idle) <= isolation.MAX_IDLE_WORKERS


def test_worker_imports_only_pymupdf() -> None:
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); import inspect_worker, pymupdf\n"
        "bad = [m for m in ('onnxruntime', 'torch', 'qurylys', 'pytesseract', 'pydantic')"
        " if m in sys.modules]\n"
        "assert not bad, bad"
    )
    subprocess.run([sys.executable, "-I", "-c", code, str(WORKER_DIR)], check=True, timeout=60)


@pytest.mark.skipif(not (SYN / "boq_ru_grid.pdf").exists(), reason="synthetic fixtures missing")
def test_table_extraction_does_not_import_onnxruntime() -> None:
    code = (
        "import sys\n"
        "from pathlib import Path\n"
        "from qurylys.document_processing.tables import extract_tables\n"
        f"r = extract_tables(Path({str(SYN / 'boq_ru_grid.pdf')!r}))\n"
        "assert r.tables\n"
        "assert 'onnxruntime' not in sys.modules\n"
        "assert 'pymupdf.layout' not in sys.modules\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True, timeout=120)
