"""Findings #7/#9: child-process isolation with limits, JSON codec, cancel."""

import signal
import subprocess
import sys
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

import pymupdf
import pytest

from qurylys.core.config import Settings
from qurylys.document_processing.cancel import PipelineCancelled
from qurylys.jobs import isolation
from qurylys.jobs.isolation import IsolationError, SubprocessPipelineRunner, run_isolated
from qurylys.jobs.runner import (
    EvidenceOutput,
    FieldOutput,
    PageOutput,
    PermanentPipelineError,
    PipelineOutput,
)


def make_pdf(path: Path, text: str = "Договор № 12/24 на сумму 1 250 000,00 тенге") -> Path:
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    doc.new_page(width=595, height=842).insert_text((72, 100), text)
    doc.save(str(path))
    return path


def test_codec_roundtrips_pipeline_output() -> None:
    out = PipelineOutput(
        pages=(PageOutput(1, Decimal("595.00"), Decimal("842.00"), 0, True, 5),),
        fields=(
            FieldOutput(
                "d",
                "date",
                normalized_date=date(2024, 1, 2),
                normalized_decimal=Decimal("1.50"),
                evidence=(
                    EvidenceOutput(1, (Decimal(1), Decimal(2), Decimal(3), Decimal(4)), "x"),
                ),
            ),
        ),
        pipeline_version="v",
        stage_timings={"inspect": 3},
        stage_errors={"ocr": "boom"},
    )
    import json

    assert isolation.decode(json.loads(json.dumps(isolation.encode(out)))) == out


def test_codec_refuses_unknown_dataclass_names() -> None:
    with pytest.raises(ValueError):
        isolation.decode({"__t": "dc", "n": "os.system", "v": {}})


def test_isolated_inspect_matches_in_process(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "a.pdf")
    res = run_isolated("inspect", pdf, memory_mb=2048, cpu_s=60, wall_timeout_s=60)
    assert res == {"encrypted": False, "page_count": 1}


def test_isolated_pipeline_equals_in_process_result(tmp_path: Path) -> None:
    from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner

    pdf = make_pdf(tmp_path / "a.pdf")
    s = Settings(pipeline_wall_timeout_s=120)
    isolated = SubprocessPipelineRunner(s).run(pdf)
    direct = PymupdfPipelineRunner().run(pdf)
    assert isolated.pages == direct.pages
    assert isolated.fields == direct.fields
    assert isolated.doc_type == direct.doc_type


def test_corrupt_pdf_surfaces_as_permanent_pipeline_error(tmp_path: Path) -> None:
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.4\nnot really a pdf")
    with pytest.raises(PermanentPipelineError):
        SubprocessPipelineRunner(Settings(pipeline_wall_timeout_s=120)).run(bad)


def test_wall_timeout_kills_the_child(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "a.pdf")
    t = time.monotonic()
    with pytest.raises(IsolationError) as ei:
        run_isolated("pipeline", pdf, memory_mb=2048, cpu_s=60, wall_timeout_s=0.01)
    assert ei.value.kind == "timeout" and time.monotonic() - t < 10


def test_timeout_is_a_permanent_resource_limit_error(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "a.pdf")
    with pytest.raises(PermanentPipelineError) as ei:
        SubprocessPipelineRunner(Settings(pipeline_wall_timeout_s=0.01)).run(pdf)
    assert ei.value.category == "resource_limit"


def test_cancel_kills_the_child(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "a.pdf")
    with pytest.raises(PipelineCancelled):
        run_isolated(
            "pipeline", pdf, memory_mb=2048, cpu_s=60, wall_timeout_s=60, cancel_check=lambda: True
        )


def test_cpu_limit_kills_a_spinning_process() -> None:
    code = (
        "from qurylys.jobs.isolation import _apply_limits\n"
        "_apply_limits(4096, 1)\n"
        "while True:\n    pass\n"
    )
    t = time.monotonic()
    proc = subprocess.run([sys.executable, "-c", code], timeout=30, check=False)
    assert proc.returncode == -signal.SIGXCPU
    assert time.monotonic() - t < 20


@pytest.mark.skipif(sys.platform == "darwin", reason="RLIMIT_AS is not enforced on macOS")
def test_memory_limit_stops_a_big_allocation() -> None:
    code = (
        "from qurylys.jobs.isolation import _apply_limits\n"
        "_apply_limits(512, 60)\n"
        "try:\n    b = bytearray(2 * 1024**3)\nexcept MemoryError:\n    raise SystemExit(7)\n"
    )
    assert subprocess.run([sys.executable, "-c", code], timeout=30, check=False).returncode == 7


def test_get_runner_uses_isolation_by_default_and_can_be_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from qurylys.jobs import runner

    monkeypatch.setattr(runner, "_runner", None)
    monkeypatch.setattr("qurylys.core.config.get_settings", lambda: Settings())
    assert isinstance(runner.get_runner(), SubprocessPipelineRunner)
    monkeypatch.setattr(
        "qurylys.core.config.get_settings", lambda: Settings(pipeline_isolation=False)
    )
    from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner

    assert isinstance(runner.get_runner(), PymupdfPipelineRunner)
