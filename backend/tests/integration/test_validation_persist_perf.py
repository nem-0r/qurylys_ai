"""_persist must use bulk statements: O(chunks), not O(findings), SQL round trips."""

import math
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import event, func, insert, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.ids import new_id
from qurylys.db.models import FindingEvent, Project, ValidationFinding, ValidationRun
from qurylys.validation import service
from qurylys.validation.model import EvalResult, FindingDraft

pytestmark = pytest.mark.integration

N_PREV = 3000
CHUNK = 1000


def seed_previous(sf: sessionmaker[Session], n: int) -> tuple[uuid.UUID, uuid.UUID]:
    """Project with a previous run of n open/confirmed findings, one created event each."""
    with sf() as s:
        project = Project(id=new_id(), name="perf")
        s.add(project)
        s.flush()
        run = ValidationRun(
            id=new_id(), project_id=project.id, status="completed", rules_version="t",
            created_at=datetime.now(UTC),
        )  # fmt: skip
        s.add(run)
        s.flush()
        ids = [new_id() for _ in range(n)]
        s.execute(
            insert(ValidationFinding),
            [
                {
                    "id": fid, "validation_run_id": run.id, "project_id": project.id,
                    "category": "missing", "severity": "warning", "rule_id": "boq.synthetic.v1",
                    "subject_key": f"k{i}", "explanation": "x", "details": {}, "evidence": [],
                    "affected_fields": [], "affected_lines": [], "fingerprint": f"fp{i}",
                    "status": "confirmed" if i % 2 else "open", "version": 1,
                }
                for i, fid in enumerate(ids)
            ],
        )  # fmt: skip
        s.execute(
            insert(FindingEvent),
            [
                {
                    "id": new_id(), "finding_id": fid, "seq": 1, "event_type": "created",
                    "from_status": None, "to_status": "open", "actor": "system", "comment": None,
                }
                for fid in ids
            ],
        )  # fmt: skip
        s.commit()
        return project.id, run.id


def test_auto_resolve_uses_bounded_number_of_statements(
    engine: Engine, session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "_CHUNK", CHUNK)
    project_id, prev_run_id = seed_previous(session_factory, N_PREV)
    # the new run re-produces k0 only; every other previous finding must be auto-resolved
    draft = FindingDraft(
        rule_id="boq.synthetic.v1", subject_key="k0", category="missing", severity="warning",
        explanation="x",
    )  # fmt: skip
    statements: list[str] = []

    def count(conn, cursor, statement, parameters, context, executemany):  # type: ignore[no-untyped-def]
        statements.append(statement)

    with session_factory() as s:
        new_run = ValidationRun(
            id=new_id(), project_id=project_id, status="running", rules_version="t",
            created_at=datetime.now(UTC),
        )  # fmt: skip
        s.add(new_run)
        s.flush()
        event.listen(engine, "before_cursor_execute", count)
        try:
            created = service._persist(s, new_run, prev_run_id, EvalResult(drafts=[draft]))
        finally:
            event.remove(engine, "before_cursor_execute", count)
        s.commit()

    chunks = math.ceil((N_PREV - 1) / CHUNK)
    assert len(created) == 1
    # prev load + 3 inserts + (seq select + update) per chunk, plus slack; never O(n)
    assert len(statements) <= 4 * chunks + 6, len(statements)
    assert len(statements) < N_PREV / 20

    with session_factory() as s:
        resolved = s.scalars(
            select(ValidationFinding).where(
                ValidationFinding.validation_run_id == prev_run_id,
                ValidationFinding.status == "resolved_by_correction",
            )
        ).all()
        assert len(resolved) == N_PREV - 1
        assert {f.version for f in resolved} == {2}
        (seq2,) = s.execute(
            select(func.count(), func.min(FindingEvent.seq))
            .where(
                FindingEvent.event_type == "auto_resolved",
                FindingEvent.finding_id.in_([f.id for f in resolved]),
            )
            .having(func.count(FindingEvent.id) == N_PREV - 1)
        ).all()
        assert seq2[1] == 2
        new = s.scalars(
            select(ValidationFinding).where(ValidationFinding.validation_run_id == new_run.id)
        ).one()
        assert new.previous_finding_id is not None and new.status == "open"
