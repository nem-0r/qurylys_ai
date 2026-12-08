"""Joined synthetic invocation/ledger/artifact checks, with intercepted HTTP only."""

import copy
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from unittest.mock import MagicMock
from uuid import uuid4

import httpx
import pytest
import test_vision_artifacts as artifact_tests
import test_vision_ledger as ledger_tests

from qurylys.db.models import VisionInvocationClaim
from qurylys.db.research_models import LlmCallLedger
from qurylys.inference.base import LlmCallError
from qurylys.jobs.vision_attempt import LocalVisionAttempt
from qurylys.jobs.vision_ledger import read_ledgered_vision_attempt


@pytest.fixture
def attempt(tmp_path):
    return artifact_tests.attempt.__wrapped__(tmp_path)


class Transport(httpx.MockTransport):
    closed = False

    def close(self):
        self.closed = True
        super().close()


def invocation(attempt, handler):
    storage, kw = attempt
    sf = MagicMock()
    session = sf.begin.return_value.__enter__.return_value
    session.scalar.return_value = None
    claim = VisionInvocationClaim(
        id=kw["attempt_id"],
        project_id=kw["source"].project_id,
        binding_sha256=kw["prepared"].binding_sha256,
    )
    session.get.side_effect = lambda model, _: (
        claim
        if model is VisionInvocationClaim
        else ledger_tests.saved(sf)
        if model is LlmCallLedger
        else None
    )
    transport = Transport(handler)
    executor = LocalVisionAttempt(
        sf,
        storage,
        **{k: v for k, v in kw.items() if k != "response"},
        base_url="http://127.0.0.1:11434/v1",
        transport=transport,
    )
    return executor, sf, transport


def reply(raw):
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": raw}, "finish_reason": "stop"}]},
    )


def test_private_snapshot_drives_wire_ledger_and_artifact(attempt):
    storage, kw = attempt
    original = copy.deepcopy(kw)
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return reply(original["response"].raw_text)

    executor, sf, transport = invocation(attempt, handler)
    sf.begin.assert_not_called()
    assert not requests  # construction neither invokes nor loads anything
    kw["prepared"].request.json_schema["properties"].clear()
    kw["prepared"].pages[0].text = "REPLACED PRIVATE TEXT"
    kw["current"].clear()
    kw["config"].extra["response_mode"] = "json_object"
    artifact = executor.execute()
    assert transport.closed
    body = requests[0]
    assert body["response_format"]["json_schema"]["schema"] == (
        original["prepared"].request.json_schema
    )
    assert body["messages"][1]["content"][-1]["image_url"]["url"] == (
        "data:image/png;base64," + original["prepared"].request.images[0].png_base64
    )
    session = MagicMock()
    session.get.return_value = ledger_tests.saved(sf)
    result = read_ledgered_vision_attempt(
        session, storage, artifact, **ledger_tests.read_kw(original)
    )
    assert result.fields[0].model_value == "Q-105"
    with pytest.raises(ValueError, match="invocation already consumed"):
        executor.execute()
    assert len(requests) == 1 and sf.begin.call_count == 3


def test_concurrent_second_execute_refused_before_http(attempt):
    entered, release = Event(), Event()
    requests = []

    def handler(request):
        requests.append(request)
        entered.set()
        assert release.wait(5)
        return reply(attempt[1]["response"].raw_text)

    executor, sf, transport = invocation(attempt, handler)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(executor.execute)
        try:
            assert entered.wait(5)
            with pytest.raises(ValueError, match="invocation already consumed"):
                executor.execute()
        finally:
            release.set()
        artifact = first.result(timeout=5)
    assert artifact.attempt_id == attempt[1]["attempt_id"]
    assert len(requests) == 1 and sf.begin.call_count == 3 and transport.closed


@pytest.mark.parametrize("phase", ["http", "ledger_begin", "ledger_commit", "storage"])
def test_failures_consume_invocation_and_close_without_replay(attempt, phase, monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        if phase == "http":
            return httpx.Response(503, text="PRIVATE RESPONSE")
        return reply(attempt[1]["response"].raw_text)

    executor, sf, transport = invocation(attempt, handler)
    if phase == "ledger_begin":
        sf.begin.side_effect = [sf.begin.return_value, OSError("uncertain synthetic begin")]
    elif phase == "ledger_commit":
        sf.begin.return_value.__exit__.side_effect = [False, OSError("uncertain synthetic commit")]
    elif phase == "storage":
        monkeypatch.setattr(attempt[0], "stage", MagicMock(side_effect=OSError("synthetic disk")))
    with pytest.raises((OSError, LlmCallError)):
        executor.execute()
    assert transport.closed
    with pytest.raises(ValueError, match="invocation already consumed"):
        executor.execute()
    assert len(requests) == 1 and sf.begin.call_count == 2
    if phase in ("http", "storage"):
        row = ledger_tests.saved(sf)
        assert row.outcome == ("infra_failure" if phase == "http" else "ok")
        assert "PRIVATE" not in (row.error or "")
    assert not list(attempt[0]._root.rglob("*.json"))


def test_invalid_json_still_preserves_raw_attempt(attempt):
    executor, sf, transport = invocation(attempt, lambda _: reply("not JSON PRIVATE"))
    artifact = executor.execute()
    data = artifact_tests.read(attempt[0], artifact)
    assert data["response"]["raw_text"] == "not JSON PRIVATE"
    assert data["validation"]["fields"] == []
    assert data["validation"]["error"] == "invalid_json"
    assert ledger_tests.saved(sf).outcome == "model_failure"
    assert transport.closed


def test_uncertain_promotion_keeps_evidence_and_never_reinvokes(attempt, monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        return reply(attempt[1]["response"].raw_text)

    storage, kw = attempt
    promote = storage.promote

    def uncertain(*args, **kwargs):
        promote(*args, **kwargs)
        raise OSError("synthetic lost promotion acknowledgement")

    monkeypatch.setattr(storage, "promote", uncertain)
    executor, sf, transport = invocation(attempt, handler)
    with pytest.raises(OSError, match="acknowledgement"):
        executor.execute()
    paths = list(storage._root.rglob("*.json"))
    assert len(paths) == 1
    content = paths[0].read_bytes()
    assert json.loads(content)["response"]["raw_text"] == kw["response"].raw_text
    with pytest.raises(ValueError, match="invocation already consumed"):
        executor.execute()
    assert paths[0].read_bytes() == content and not list(storage._tmp.glob("*.part"))
    assert len(requests) == 1 and sf.begin.call_count == 2 and transport.closed


@pytest.mark.parametrize("field", ["input_tokens", "output_tokens", "content", "id", "finish"])
def test_malformed_success_metadata_cannot_leak_into_ledger(attempt, field):
    private = "PRIVATE_PROVIDER_ECHO"
    data = {
        "choices": [
            {"message": {"content": attempt[1]["response"].raw_text}, "finish_reason": "stop"}
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 4},
        "id": "synthetic",
    }
    if field in ("input_tokens", "output_tokens"):
        data["usage"]["prompt_tokens" if field == "input_tokens" else "completion_tokens"] = private
    elif field == "content":
        data["choices"][0]["message"]["content"] = {"echo": private}
    elif field == "id":
        data["id"] = {"echo": private}
    else:
        data["choices"][0]["finish_reason"] = {"echo": private}
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=data)

    executor, sf, transport = invocation(attempt, handler)
    with pytest.raises(LlmCallError) as raised:
        executor.execute()
    assert private not in str(raised.value)
    row = ledger_tests.saved(sf)
    assert row.outcome == "infra_failure" and row.failure_kind == "infra"
    assert private not in row.error
    with pytest.raises(ValueError, match="consumed"):
        executor.execute()
    assert len(requests) == 1 and sf.begin.call_count == 2 and transport.closed
    assert not list(attempt[0]._root.rglob("*.json"))


@pytest.mark.parametrize("change", ["endpoint", "source", "config"])
def test_refused_construction_has_no_http_or_ledger(attempt, change):
    storage, kw = attempt
    kwargs = {k: v for k, v in kw.items() if k != "response"}
    endpoint = "http://127.0.0.1:11434/v1"
    if change == "endpoint":
        endpoint = "https://example.invalid/v1"
    elif change == "source":
        kwargs["source"] = replace(kw["source"], generation_id=uuid4())
    else:
        kwargs["config"] = kw["config"].model_copy(update={"model_version": None})
    sf, handler = MagicMock(), MagicMock()
    with pytest.raises((ValueError, LlmCallError)):
        LocalVisionAttempt(sf, storage, **kwargs, base_url=endpoint, transport=Transport(handler))
    handler.assert_not_called()
    sf.begin.assert_not_called()


@pytest.mark.parametrize("phase", ["begin", "execute", "commit", "conflict", "historical_ledger"])
def test_claim_refusal_never_constructs_client_or_replays(attempt, phase, monkeypatch):
    executor, sf, transport = invocation(attempt, MagicMock())
    builder = MagicMock(side_effect=AssertionError("client must not be constructed"))
    monkeypatch.setattr("qurylys.jobs.vision_attempt.build_guarded_vision_provider", builder)
    context = sf.begin.return_value
    session = context.__enter__.return_value
    if phase == "begin":
        sf.begin.side_effect = OSError("synthetic admission unavailable")
    elif phase == "execute":
        session.execute.side_effect = OSError("synthetic admission failed")
    elif phase == "commit":
        context.__exit__.side_effect = OSError("synthetic uncertain admission commit")
    elif phase == "conflict":
        session.execute.return_value.scalar_one_or_none.return_value = None
    else:
        session.scalar.return_value = attempt[1]["attempt_id"]
    with pytest.raises((OSError, ValueError)):
        executor.execute()
    with pytest.raises(ValueError, match="consumed"):
        executor.execute()
    builder.assert_not_called()
    assert sf.begin.call_count == 1
    assert not transport.closed  # no owned client was created
    assert not list(attempt[0]._root.rglob("*.json"))


def test_claim_commit_precedes_client_and_http(attempt, monkeypatch):
    events = []
    executor, sf, _ = invocation(
        attempt, lambda _: (events.append("http"), reply(attempt[1]["response"].raw_text))[1]
    )
    sf.begin.return_value.__exit__.side_effect = lambda *args: events.append("commit")
    from qurylys.jobs.vision_attempt import build_guarded_vision_provider

    def build(*args, **kwargs):
        events.append("client")
        return build_guarded_vision_provider(*args, **kwargs)

    monkeypatch.setattr("qurylys.jobs.vision_attempt.build_guarded_vision_provider", build)
    executor.execute()
    assert events == ["commit", "client", "http", "commit", "commit"]


def test_independent_executors_share_permanent_claim(attempt, tmp_path):
    """Real file SQLite constraint/transactions; not a PostgreSQL runtime proof."""
    from sqlalchemy import create_engine, select, text
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import sessionmaker

    from qurylys.db.models import VisionInvocationClaim

    engine = create_engine(f"sqlite:///{tmp_path / 'claims.db'}")
    VisionInvocationClaim.__table__.create(engine)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE llm_call_ledger (id CHAR(32) PRIMARY KEY)"))
    sf = sessionmaker(engine)
    requests = []
    entered, release = Event(), Event()

    def handler(request):
        requests.append(request)
        entered.set()
        assert release.wait(5)
        return httpx.Response(503)

    def executor():
        storage, kw = attempt
        return LocalVisionAttempt(
            sf,
            storage,
            **{k: v for k, v in kw.items() if k != "response"},
            base_url="http://127.0.0.1:11434/v1",
            transport=Transport(handler),
        )

    try:
        first, second = executor(), executor()
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(first.execute)
            try:
                assert entered.wait(5)
                with pytest.raises(ValueError, match="already claimed"):
                    second.execute()
            finally:
                release.set()
            # SQLite intentionally has only a ledger ID stub. Failed result persistence
            # cannot release the independently committed admission.
            with pytest.raises(OperationalError):
                pending.result(timeout=5)
        with pytest.raises(ValueError, match="already claimed"):
            executor().execute()
        with sf() as session:
            row = session.scalars(select(VisionInvocationClaim)).one()
            assert row.id == attempt[1]["attempt_id"]
            assert row.binding_sha256 == attempt[1]["prepared"].binding_sha256
        assert len(requests) == 1
    finally:
        engine.dispose()


def test_historical_ledger_blocks_new_executor_without_leaving_claim(attempt, tmp_path):
    from sqlalchemy import create_engine, select, text
    from sqlalchemy.orm import sessionmaker

    from qurylys.db.models import VisionInvocationClaim

    engine = create_engine(f"sqlite:///{tmp_path / 'historical.db'}")
    VisionInvocationClaim.__table__.create(engine)
    storage, kw = attempt
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE llm_call_ledger (id CHAR(32) PRIMARY KEY)"))
            connection.execute(
                text("INSERT INTO llm_call_ledger (id) VALUES (:id)"),
                {"id": kw["attempt_id"].hex},
            )
        sf = sessionmaker(engine)
        handler = MagicMock(side_effect=AssertionError("must refuse before HTTP"))
        executor = LocalVisionAttempt(
            sf,
            storage,
            **{k: v for k, v in kw.items() if k != "response"},
            base_url="http://127.0.0.1:11434/v1",
            transport=Transport(handler),
        )
        with pytest.raises(ValueError, match="already ledgered"):
            executor.execute()
        with sf() as session:
            assert session.scalars(select(VisionInvocationClaim)).all() == []
        handler.assert_not_called()
    finally:
        engine.dispose()


@pytest.mark.parametrize("residue", ["evidence", "normalized_candidate"])
def test_inconsistent_missing_snapshot_refuses_before_claim_or_http(attempt, residue):
    from qurylys.extraction.models import Evidence
    from qurylys.extraction.vision.source import _binding

    storage, kw = attempt
    value = (
        Evidence(
            page_no=1,
            bbox=(10, 10, 50, 30),
            page_width=595,
            page_height=842,
            text_span="Q-105",
            char_start=0,
            char_end=5,
        )
        if residue == "evidence"
        else "Q-105"
    )
    current = [kw["current"][0].model_copy(update={residue: value})]
    prepared = replace(
        kw["prepared"],
        binding_sha256=_binding(
            kw["source"], kw["prepared"].request, kw["prepared"].pages, current
        ),
    )
    sf, handler = MagicMock(), MagicMock()
    kwargs = {k: v for k, v in kw.items() if k not in ("response", "current", "prepared")}
    with pytest.raises(ValueError, match="not_found field contains prediction data"):
        LocalVisionAttempt(
            sf,
            storage,
            **kwargs,
            prepared=prepared,
            current=current,
            base_url="http://127.0.0.1:11434/v1",
            transport=Transport(handler),
        )
    sf.begin.assert_not_called()
    handler.assert_not_called()
    assert not list(storage._root.rglob("*.json"))
