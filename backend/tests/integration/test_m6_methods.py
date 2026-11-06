"""M6: processing_job.methods, llm job_stage rows, llm.unlocated finding, migration 0006."""

from __future__ import annotations

import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from conftest import BACKEND, TEST_DB, RecordingEnqueuer, make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner, sample_output
from test_api_projects_documents import upload
from test_findings_api import by_rule, findings, validate

from alembic import command
from qurylys.core.config import get_settings
from qurylys.db.models import JobStage, ProcessingJob
from qurylys.jobs import runner as runner_module
from qurylys.jobs import tasks
from qurylys.jobs.runner import FieldOutput, PageOutput, PipelineOutput
from qurylys.jobs.service import Outcome, run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


class MethodsRunner(StubRunner):
    def __init__(self, output: PipelineOutput | None = None) -> None:
        super().__init__(output)
        self.methods: list[tuple[str, ...] | None] = []

    def run(self, pdf_path: Path, methods: Any = None) -> PipelineOutput:
        self.methods.append(tuple(methods) if methods is not None else None)
        return super().run(pdf_path)


def _job_methods(sf: sessionmaker[Session], job_id: str) -> list[str]:
    with sf() as s:
        return list(s.get_one(ProcessingJob, uuid.UUID(job_id)).methods)


def _processed(client: TestClient, project_id: str, sf: sessionmaker[Session], st: LocalStorage):
    r = upload(client, project_id, make_pdf("m6"), "c.pdf")
    run_job(uuid.UUID(r.json()["job_id"]), session_factory=sf, storage=st, runner=StubRunner())
    return r.json()["document_id"], r.json()["job_id"]


# ------------------------------------------------------------------ API + task


def test_process_and_reprocess_write_methods_on_the_job_row(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    enqueuer: RecordingEnqueuer,
) -> None:
    doc_id, first = _processed(client, project_id, session_factory, storage)
    assert _job_methods(session_factory, first) == ["rule"]
    r = client.post(f"/api/v1/documents/{doc_id}/reprocess", json={"methods": ["rule", "llm"]})
    assert r.status_code == 202, r.text
    assert _job_methods(session_factory, r.json()["id"]) == ["rule", "llm"]
    assert enqueuer.calls[-1] == uuid.UUID(r.json()["id"])


def test_task_passes_job_methods_to_the_runner(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    doc_id, _ = _processed(client, project_id, session_factory, storage)
    runner = MethodsRunner()
    monkeypatch.setattr(tasks, "SessionLocal", session_factory)
    monkeypatch.setattr(tasks, "_storage", lambda: storage)
    runner_module.set_runner(runner)
    try:
        r = client.post(f"/api/v1/documents/{doc_id}/reprocess", json={"methods": ["rule", "llm"]})
        assert tasks.process_document(r.json()["id"]) == "completed"
        # duplicate delivery of the same job: skipped, runner not called again
        assert tasks.process_document(r.json()["id"]) == Outcome.SKIPPED.value
        r2 = client.post(f"/api/v1/documents/{doc_id}/reprocess")
        tasks.process_document(r2.json()["id"])
    finally:
        runner_module.set_runner(None)
    assert runner.methods == [("rule", "llm"), ("rule",)]


def test_legacy_runner_without_methods_kwarg_still_works(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    r = upload(client, project_id, make_pdf("legacy"), "c.pdf")
    runner = StubRunner()  # run(self, pdf_path) only
    out = run_job(
        uuid.UUID(r.json()["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=runner,
    )
    assert out is Outcome.COMPLETED and runner.calls == 1


def test_methods_check_constraint(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session]
) -> None:
    r = upload(client, project_id, make_pdf("ck"), "c.pdf")
    for bad in ("{}", "{vlm}", "{rule,vlm}"):
        with session_factory() as s, pytest.raises(IntegrityError):
            s.execute(
                text("UPDATE processing_job SET methods = :m WHERE id = :i"),
                {"m": bad, "i": r.json()["job_id"]},
            )
            s.commit()


# ------------------------------------------------------------------ llm stage rows


def test_llm_stage_rows_timing_and_error(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    ok = upload(client, project_id, make_pdf("a"), "a.pdf")
    out = sample_output()
    run_job(
        uuid.UUID(ok.json()["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(
            PipelineOutput(out.pages, out.fields, "t", stage_timings={"extract": 5, "llm": 321})
        ),
    )
    bad = upload(client, project_id, make_pdf("b"), "b.pdf")
    run_job(
        uuid.UUID(bad.json()["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(
            PipelineOutput(
                out.pages,
                out.fields,
                "t",
                stage_timings={"extract": 5},
                stage_errors={"llm": "provider_unavailable: down"},
            )
        ),
    )
    with session_factory() as s:
        rows = {
            (str(r.job_id), r.stage): r
            for r in s.scalars(select(JobStage).where(JobStage.stage == "llm"))
        }
    good = rows[(ok.json()["job_id"], "llm")]
    assert (good.status, good.duration_ms, good.error_detail) == ("succeeded", 321, None)
    failed = rows[(bad.json()["job_id"], "llm")]
    assert failed.status == "failed" and failed.error_code == "stage_error"
    assert failed.error_detail == "provider_unavailable: down"


# ------------------------------------------------------------------ llm.unlocated finding


def _llm_output() -> PipelineOutput:
    return PipelineOutput(
        pages=(PageOutput(1, Decimal("595.00"), Decimal("842.00"), 0, True, 5),),
        fields=(
            FieldOutput(
                field_name="contract_number", value_type="string", raw_value="15/СМР-2025",
                normalized_value="15/СМР-2025",
            ),
            FieldOutput(
                field_name="completion_deadline", value_type="string", method="llm",
                raw_value="31.12.2031", normalized_value="2031-12-31",
                rule_id="llm.extract.llmx-v1",
            ),
        ),
        pipeline_version="test-1",
        methods=("rule", "llm"),
        doc_type="contract",
        stage_timings={"extract": 1, "llm": 2},
    )  # fmt: skip


def test_unlocated_llm_field_finding_resolved_by_human_correction(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    r = upload(client, project_id, make_pdf("c"), "c.pdf", form={"doc_type": "contract"})
    doc_id = r.json()["document_id"]
    run_job(
        uuid.UUID(r.json()["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(_llm_output()),
    )
    validate(client, project_id)
    (f,) = by_rule(findings(client, project_id), "llm.unlocated.v1")
    assert (f["category"], f["severity"]) == ("requires_review", "warning")
    assert f["explanation"] == (
        "Значение получено моделью, источник в документе не найден — требуется проверка"
    )
    assert f["details"]["field"] == "completion_deadline" and f["affected_field_ids"]

    # carry-over: an untouched condition keeps a confirmed status on re-run
    patched = client.patch(
        f"/api/v1/findings/{f['id']}",
        json={"status": "confirmed", "expected_version": 1, "comment": "проверю"},
    )
    assert patched.status_code == 200, patched.text
    validate(client, project_id)
    (again,) = by_rule(findings(client, project_id), "llm.unlocated.v1")
    assert again["status"] == "confirmed"

    fields = {
        x["field_name"]: x
        for x in client.get(f"/api/v1/documents/{doc_id}/fields").json()["fields"]
    }
    rv = client.post(
        f"/api/v1/documents/{doc_id}/fields/{fields['completion_deadline']['id']}/reviews",
        json={
            "action": "correct",
            "value": "2025-12-31",
            "reason_code": "other",
            "comment": "по тексту договора",
            "expected_seq": 0,
        },
    )
    assert rv.status_code == 201, rv.text
    validate(client, project_id)
    assert by_rule(findings(client, project_id), "llm.unlocated.v1") == []
    old = client.get(f"/api/v1/findings/{again['id']}").json()
    assert old["status"] == "resolved_by_correction"


# ------------------------------------------------------------------ migration 0006


def test_migration_0006_up_down_up_and_check(engine: Engine) -> None:
    url = make_url(get_settings().database_url).set(database=TEST_DB)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.set_main_option(
        "sqlalchemy.url", url.render_as_string(hide_password=False).replace("%", "%%")
    )
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1
    assert "0006" in {revision.revision for revision in script.walk_revisions(head=heads[0])}

    def has_methods() -> bool:
        with engine.connect() as c:
            return bool(
                c.scalar(
                    text(
                        "SELECT count(*) FROM information_schema.columns "
                        "WHERE table_name='processing_job' AND column_name='methods'"
                    )
                )
            )

    assert has_methods()
    command.downgrade(cfg, "0005")
    assert not has_methods()
    with engine.begin() as c:  # a pre-0006 job row, to see the backfill on the way up
        c.execute(text("SET LOCAL session_replication_role = replica"))
        c.execute(text("TRUNCATE project CASCADE"))
        pid, did = uuid.uuid4(), uuid.uuid4()
        c.execute(text("INSERT INTO project (id, name) VALUES (:i, 'p')"), {"i": pid})
        cols = "id, project_id, filename_original, storage_key, sha256, mime_type, size_bytes"
        c.execute(
            text(
                f"INSERT INTO document ({cols}, doc_type, status) "
                "VALUES (:d, :p, 'a.pdf', 'k', 'x', 'application/pdf', 1, 'contract', 'UPLOADED')"
            ),
            {"d": did, "p": pid},
        )
        c.execute(
            text(
                "INSERT INTO processing_job (id, document_id, status) VALUES (:j, :d, 'COMPLETED')"
            ),
            {"j": uuid.uuid4(), "d": did},
        )
    command.upgrade(cfg, "head")
    assert has_methods()
    with engine.connect() as c:
        assert c.scalar(text("SELECT methods FROM processing_job")) == ["rule"]
    command.check(cfg)  # models and migrations agree

    # tidy up the table the way other tests expect
    with engine.begin() as c:
        c.execute(text("SET LOCAL session_replication_role = replica"))
        c.execute(text("TRUNCATE project CASCADE"))
    create_engine(url).dispose()


def test_r2b_unlocated_llm_finding_for_upload_without_doc_type(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    """Round-2 #13: an upload without doc_type (stored as 'unknown') still gets the warning."""
    from dataclasses import replace

    r = upload(client, project_id, make_pdf("c"), "c.pdf")
    run_job(
        uuid.UUID(r.json()["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(replace(_llm_output(), doc_type="unknown")),
    )
    validate(client, project_id)
    (f,) = by_rule(findings(client, project_id), "llm.unlocated.v1")
    assert f["details"]["field"] == "completion_deadline"
