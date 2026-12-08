"""Synthetic ledger admission and artifact join; no database/model calls."""

import copy
from dataclasses import replace
from unittest.mock import MagicMock
from uuid import uuid4

import httpx
import pytest
import test_vision_artifacts as artifact_tests

from qurylys.db.research_models import LlmCallLedger
from qurylys.inference.base import CallPurpose, LedgerEntry
from qurylys.inference.vision import build_guarded_vision_provider
from qurylys.jobs.vision_artifacts import persist_vision_attempt
from qurylys.jobs.vision_ledger import VisionAttemptLedger, read_ledgered_vision_attempt


@pytest.fixture
def attempt(tmp_path):
    return artifact_tests.attempt.__wrapped__(tmp_path)


def writer(sf, kw):
    return VisionAttemptLedger(sf, **{k: v for k, v in kw.items() if k != "response"})


def entry(kw, **changes):
    return LedgerEntry(
        **(
            dict(
                purpose=CallPurpose.EXTRACTION,
                config=kw["config"],
                is_hosted=False,
                project_id=str(kw["source"].project_id),
                outcome="ok",
            )
            | changes
        )
    )


def saved(sf):
    return next(
        call.args[0]
        for call in sf.begin.return_value.__enter__.return_value.add.call_args_list
        if isinstance(call.args[0], LlmCallLedger)
    )


def read_kw(kw):
    return {k: v for k, v in kw.items() if k not in ("response", "attempt_id")}


def test_guard_to_ledger_to_artifact(attempt):
    storage, kw = attempt
    sf = MagicMock()
    requests = []

    def reply(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": kw["response"].raw_text}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 42, "completion_tokens": 8},
            },
        )

    guard = build_guarded_vision_provider(
        kw["config"],
        writer(sf, kw),
        base_url="http://127.0.0.1:11434/v1",
        project_id=str(kw["source"].project_id),
        transport=httpx.MockTransport(reply),
    )
    try:
        kw["response"] = guard.complete_structured(kw["prepared"].request)
    finally:
        guard.close()
    row = saved(sf)
    assert row.id == kw["attempt_id"]
    assert row.input_tokens == 42 and row.output_tokens == 8
    assert row.config["vision_attempt"]["binding_sha256"] == kw["prepared"].binding_sha256
    assert "Q-105" not in str(row.config)
    artifact = persist_vision_attempt(storage, **kw)
    session = MagicMock()
    session.get.return_value = row
    result = read_ledgered_vision_attempt(session, storage, artifact, **read_kw(kw))
    assert result.fields[0].model_value == "Q-105"
    assert len(requests) == sf.begin.call_count == 1
    assert kw["config"].extra == {}


@pytest.mark.parametrize(
    "change",
    [
        {"purpose": CallPurpose.RESEARCH},
        {"is_hosted": True},
        {"project_id": str(uuid4())},
        {"experiment_run_id": str(uuid4())},
        {"model_call_id": str(uuid4())},
        {"attempt_no": 2},
    ],
)
def test_mismatch_refused_without_replay(attempt, change):
    _, kw = attempt
    sf = MagicMock()
    ledger = writer(sf, kw)
    with pytest.raises(ValueError, match="mismatch"):
        ledger.record(entry(kw, **change))
    with pytest.raises(ValueError, match="consumed"):
        ledger.record(entry(kw))
    sf.begin.assert_not_called()


@pytest.mark.parametrize("phase", ["begin", "add", "commit"])
def test_uncertain_write_not_replayed(attempt, phase):
    _, kw = attempt
    sf = MagicMock()
    context = sf.begin.return_value
    if phase == "begin":
        sf.begin.side_effect = OSError("synthetic")
    elif phase == "add":
        context.__enter__.return_value.add.side_effect = OSError("synthetic")
    else:
        context.__exit__.side_effect = OSError("synthetic")
    ledger = writer(sf, kw)
    with pytest.raises(OSError):
        ledger.record(entry(kw))
    with pytest.raises(ValueError, match="consumed"):
        ledger.record(entry(kw))
    assert sf.begin.call_count == 1


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "id",
        "project_id",
        "purpose",
        "is_hosted",
        "model_call_id",
        "experiment_run_id",
        "attempt_no",
        "outcome",
        "failure_kind",
        "error",
        "provider",
        "model_id",
        "config",
        "source",
        "generation",
        "binding",
        "version",
    ],
)
def test_unrelated_ledger_refused_before_storage(attempt, mutation, monkeypatch):
    storage, kw = attempt
    sf = MagicMock()
    writer(sf, kw).record(entry(kw))
    row = saved(sf)
    artifact = persist_vision_attempt(storage, **kw)
    if mutation == "missing":
        row = None
    elif mutation in ("source", "generation", "binding", "version"):
        row.config = copy.deepcopy(row.config)
        key = {
            "source": "original_sha256",
            "generation": "generation_id",
            "binding": "binding_sha256",
            "version": "version",
        }[mutation]
        row.config["vision_attempt"][key] = "unrelated"
    else:
        value = {
            "id": uuid4(),
            "project_id": uuid4(),
            "purpose": "research",
            "is_hosted": True,
            "model_call_id": uuid4(),
            "experiment_run_id": uuid4(),
            "attempt_no": 2,
            "outcome": "model_failure",
            "failure_kind": "model",
            "error": "PRIVATE",
            "provider": "different",
            "model_id": "different",
            "config": {},
        }[mutation]
        setattr(row, mutation, value)
    session = MagicMock()
    session.get.return_value = row
    opened = MagicMock(side_effect=AssertionError("must refuse before artifact read"))
    monkeypatch.setattr(storage, "open", opened)
    with pytest.raises(ValueError, match=r"^vision ledger provenance mismatch$"):
        read_ledgered_vision_attempt(session, storage, artifact, **read_kw(kw))
    opened.assert_not_called()


def test_stale_snapshot_and_config_mutation(attempt):
    _, kw = attempt
    sf = MagicMock()
    with pytest.raises(ValueError, match="stale"):
        writer(sf, kw | {"source": replace(kw["source"], generation_id=uuid4())})
    ledger = writer(sf, kw)
    kw["config"].extra["response_mode"] = "json_object"
    with pytest.raises(ValueError, match="mismatch"):
        ledger.record(entry(kw))
    sf.begin.assert_not_called()
