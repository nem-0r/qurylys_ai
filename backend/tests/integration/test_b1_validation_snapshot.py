"""Findings #11 (consistent input snapshot) and #18 (no N+1 while loading validation inputs)."""

from __future__ import annotations

import re
import threading
import time
import uuid
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from test_boq_pipeline import process_boq
from test_findings_api import process_contract

from qurylys.db.models import ExtractedField, ExtractionRun
from qurylys.documents import review as review_service
from qurylys.storage import LocalStorage
from qurylys.validation import service

pytestmark = pytest.mark.integration

CONTRACTS = ("contract_ru", "contract_kk")
BOQS = ("boq_ru_grid", "boq_kk_grid", "boq_ru_borderless", "boq_ru_arith_error")


def _seed(
    client: TestClient,
    project_id: str,
    sf: sessionmaker[Session],
    storage: LocalStorage,
    contracts: tuple[str, ...],
    boqs: tuple[str, ...],
) -> list[str]:
    ids = [process_contract(client, project_id, sf, storage, n) for n in contracts]
    for n in boqs:
        process_boq(client, project_id, sf, storage, n)
    return ids


class _Counter:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.statements: list[str] = []

    def __enter__(self) -> _Counter:
        event.listen(self.engine, "before_cursor_execute", self._hook)
        return self

    def __exit__(self, *_: object) -> None:
        event.remove(self.engine, "before_cursor_execute", self._hook)

    def _hook(self, conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if statement.lstrip().upper().startswith(("SELECT", "INSERT", "UPDATE")):
            self.statements.append(statement)


def _queries_for_load(engine: Engine, sf: sessionmaker[Session], pid: str) -> int:
    with sf() as s, _Counter(engine) as c:
        service.load_inputs(s, uuid.UUID(pid))
        s.rollback()
    return len(c.statements)


# ----------------------------------------------------------------------------- #18


def test_load_inputs_query_count_does_not_grow_with_project_size(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    engine: Engine,
) -> None:
    _seed(client, project_id, session_factory, storage, CONTRACTS[:1], BOQS[:1])
    small = _queries_for_load(engine, session_factory, project_id)
    _seed(client, project_id, session_factory, storage, CONTRACTS[1:], BOQS[1:])
    large = _queries_for_load(engine, session_factory, project_id)
    print(f"load_inputs statements: 2 docs -> {small}, 6 docs -> {large}")
    assert large == small  # constant: batched, not per document / per field / per row
    assert large <= 10


# ----------------------------------------------------------------------------- #11


def _correct_everything(
    sf: sessionmaker[Session], doc_ids: list[str]
) -> dict[tuple[str, str], str]:
    """One transaction that corrects every string/date/decimal field of every contract."""
    corrected: dict[tuple[str, str], str] = {}
    with sf() as s:
        for did in doc_ids:
            doc_id = uuid.UUID(did)
            run_id = s.scalar(
                select(ExtractionRun.id)
                .where(ExtractionRun.document_id == doc_id)
                .order_by(ExtractionRun.created_at.desc())
            )
            for f in s.scalars(
                select(ExtractedField).where(ExtractedField.extraction_run_id == run_id)
            ):
                if f.normalized_value is None:
                    continue
                if f.field_name == "contract_number":
                    new = f.normalized_value + "-X"
                elif f.field_name == "total_amount":
                    new = str(Decimal(f.normalized_value) + 1)
                elif f.field_name == "currency":
                    new = "USD"
                elif f.field_name == "contract_date":
                    new = date(2001, 1, 1).isoformat()
                else:
                    continue
                review_service.add_review(
                    s, f, doc_id, action="correct", value=new, reason_code="wrong_value",
                    comment=None, reviewer="t", expected_seq=0, commit=False,
                )  # fmt: skip
                corrected[(did, f.field_name)] = new
        s.commit()
    return corrected


def test_validation_reads_one_consistent_snapshot_under_concurrent_corrections(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A writer commits corrections to ALL contract fields in one transaction while validation
    is part-way through loading its inputs. Validation must see all of them or none."""
    ids = _seed(client, project_id, session_factory, storage, CONTRACTS, ())
    seen: dict[str, Any] = {}
    real_evaluate = service.evaluate

    def spy(boqs: Any, contracts: Any, cfg: Any) -> Any:
        seen["contracts"] = contracts
        return real_evaluate(boqs, contracts, cfg)

    monkeypatch.setattr(service, "evaluate", spy)

    reached, release = threading.Event(), threading.Event()
    me: dict[str, int] = {}
    reviews = {"n": 0, "batched": 0}
    pattern = re.compile(r"FROM (field_review|field_evidence)")

    def hook(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if threading.get_ident() != me.get("tid") or reached.is_set():
            return
        m = pattern.search(statement)
        if not m:
            return
        if m.group(1) == "field_review":
            reviews["n"] += 1
            reviews["batched"] += "DISTINCT" in statement
            if reviews["n"] < 7:  # per-field loader: stop at the last field of the first contract
                return
        elif not reviews["batched"]:
            return  # per-field loader: only the review reads are the interesting boundary
        # batched loader: stop right after its one review read, before the remaining reads
        reached.set()
        assert release.wait(30), "writer never released the loader"

    event.listen(engine, "before_cursor_execute", hook)
    outcome: dict[str, Any] = {}

    def validate() -> None:
        me["tid"] = threading.get_ident()
        try:
            with session_factory() as s:
                service.run_validation(s, uuid.UUID(project_id))
        except BaseException as exc:  # surfaced in the main thread
            outcome["error"] = exc

    t = threading.Thread(target=validate)
    t.start()
    try:
        assert reached.wait(30), "validation never reached the pause point"
        corrected = _correct_everything(session_factory, ids)
    finally:
        release.set()
        t.join(30)
        event.remove(engine, "before_cursor_execute", hook)
    assert "error" not in outcome, outcome
    assert corrected

    flags: list[bool] = []
    for c in seen["contracts"]:
        did = str(c.document_id)
        if (did, "contract_number") in corrected:
            flags.append(c.contract_number == corrected[(did, "contract_number")])
        if (did, "total_amount") in corrected:
            flags.append(c.total_amount == Decimal(corrected[(did, "total_amount")]))
        if (did, "currency") in corrected:
            flags.append(c.currency == "USD")
        if (did, "contract_date") in corrected:
            flags.append(c.contract_date == date(2001, 1, 1))
    assert len(flags) >= 6
    assert len(set(flags)) == 1, f"validation mixed old and new values: {flags}"


def _blocked_on_lock(engine: Engine) -> bool:
    with engine.connect() as c:
        n = c.execute(
            text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted")
        ).scalar_one()
    return int(n) > 0


def _wait(cond: Callable[[], bool], what: str, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < deadline, f"timeout waiting for {what}"
        threading.Event().wait(0.02)


def test_snapshot_is_taken_after_the_project_lock_is_won(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Validation blocked on the project lock must read data committed WHILE it waited."""
    ids = _seed(client, project_id, session_factory, storage, CONTRACTS[:1], ())
    seen: dict[str, Any] = {}
    real_evaluate = service.evaluate

    def spy(boqs: Any, contracts: Any, cfg: Any) -> Any:
        seen["contracts"] = contracts
        return real_evaluate(boqs, contracts, cfg)

    monkeypatch.setattr(service, "evaluate", spy)
    holder = session_factory()
    service._lock_project(holder, uuid.UUID(project_id))  # another validation owns the lock
    t = threading.Thread(
        target=lambda: service.run_validation(session_factory(), uuid.UUID(project_id))
    )
    t.start()
    try:
        _wait(lambda: _blocked_on_lock(engine), "validation to block on the project lock")
        corrected = _correct_everything(session_factory, ids)
    finally:
        holder.rollback()
        holder.close()
        t.join(30)
    (c,) = seen["contracts"]
    assert c.contract_number == corrected[(ids[0], "contract_number")]
    assert c.total_amount == Decimal(corrected[(ids[0], "total_amount")])
