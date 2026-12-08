"""Synthetic immutable attempt persistence; no provider, DB, or product jobs."""

import hashlib
import json
from dataclasses import replace
from uuid import uuid4

import pymupdf
import pytest

from qurylys.extraction.models import ExtractedField
from qurylys.extraction.vision.source import VisionSource, prepare_vision_source
from qurylys.inference.base import LlmCallError, LlmResponse, ModelConfig
from qurylys.jobs.vision_artifacts import persist_vision_attempt, read_vision_attempt
from qurylys.storage.base import ObjectExists
from qurylys.storage.local import LocalStorage


@pytest.fixture
def attempt(tmp_path):
    pdf = tmp_path / "synthetic.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((40, 60), "Contract Q-105")
        doc.save(pdf)
    source = VisionSource(uuid4(), uuid4(), uuid4(), hashlib.sha256(pdf.read_bytes()).hexdigest())
    current = [ExtractedField.not_found("contract_number", "string")]
    return LocalStorage(tmp_path / "storage"), {
        "attempt_id": uuid4(),
        "prepared": prepare_vision_source(pdf, source, current, [(1, None)]),
        "source": source,
        "current": current,
        "config": ModelConfig(
            provider="ollama", model_id="synthetic-only", model_version="test-v1"
        ),
        "response": LlmResponse(raw_text=' {"contract_number": "Q-105"}\n', latency_ms=4),
    }


def read(storage, artifact):
    with storage.open("originals", artifact.key) as stream:
        content = stream.read()
    assert hashlib.sha256(content).hexdigest() == artifact.sha256
    assert len(content) == artifact.size_bytes
    return json.loads(content)


def test_complete_private_envelope_preserves_exact_response_and_request(attempt):
    storage, kwargs = attempt
    artifact = persist_vision_attempt(storage, **kwargs)
    data = read(storage, artifact)
    assert data["response"]["raw_text"] == kwargs["response"].raw_text
    assert data["request"] == kwargs["prepared"].request.model_dump(mode="json")
    assert data["source"]["generation_id"] == str(kwargs["source"].generation_id)
    assert data["binding_sha256"] == kwargs["prepared"].binding_sha256
    assert data["model_config"]["model_version"] == "test-v1"
    assert data["publication"] == "unpublished_attempt"
    assert data["validation_version"] == "vision-validation-1.1.3"
    field = data["validation"]["fields"][0]
    assert field["model_value"] == "Q-105"
    assert field["requires_review"] is True
    assert field["evidence"]["page_no"] == 1
    assert storage.local_path("originals", artifact.key).stat().st_mode & 0o777 == 0o400
    assert not list(storage._tmp.glob("*.part"))
    assert "Q-105" not in repr(artifact)


def test_repeat_attempt_cannot_overwrite_or_truncate(attempt):
    storage, kwargs = attempt
    artifact = persist_vision_attempt(storage, **kwargs)
    before = storage.local_path("originals", artifact.key).read_bytes()
    kwargs["response"] = LlmResponse(raw_text='{"contract_number":"FORGED"}', latency_ms=5)
    with pytest.raises(ObjectExists):
        persist_vision_attempt(storage, **kwargs)
    assert storage.local_path("originals", artifact.key).read_bytes() == before
    assert not list(storage._tmp.glob("*.part"))


def test_new_attempt_appends_without_replacing_prior_evidence(attempt):
    storage, kwargs = attempt
    first = persist_vision_attempt(storage, **kwargs)
    kwargs["attempt_id"] = uuid4()
    kwargs["response"] = LlmResponse(raw_text='{"contract_number":null}', latency_ms=1)
    second = persist_vision_attempt(storage, **kwargs)
    assert first.key != second.key
    assert read(storage, first)["validation"]["fields"][0]["model_value"] == "Q-105"
    assert read(storage, second)["validation"]["fields"] == []


def test_staging_failure_returns_no_reference_or_published_file(attempt, monkeypatch):
    storage, kwargs = attempt

    def fail(*args, **kwargs):
        raise OSError("synthetic disk admission failure")

    monkeypatch.setattr(storage, "stage", fail)
    with pytest.raises(OSError, match="admission"):
        persist_vision_attempt(storage, **kwargs)
    assert not (storage._root / "originals").exists()


@pytest.mark.parametrize("mutation", ["generation", "fields", "request"])
def test_stale_input_refused_before_storage(attempt, mutation):
    storage, kwargs = attempt
    if mutation == "generation":
        kwargs["source"] = replace(kwargs["source"], generation_id=uuid4())
    elif mutation == "fields":
        kwargs["current"] = [ExtractedField.not_found("contract_number", "string", "changed")]
    else:
        kwargs["prepared"].request.json_schema["required"].clear()
    with pytest.raises(ValueError, match="stale"):
        persist_vision_attempt(storage, **kwargs)
    assert not (storage._root / "originals").exists()
    assert not list(storage._tmp.glob("*.part"))


@pytest.mark.parametrize("raw", ["not JSON", "[]", "null", '{"contract_number":19}'])
def test_invalid_model_output_is_preserved_without_fabricated_candidates(attempt, raw):
    storage, kwargs = attempt
    # Incorrect provider parsed cache must never fabricate a value absent from raw.
    kwargs["response"] = LlmResponse(
        raw_text=raw, parsed={"contract_number": "FORGED"}, latency_ms=0
    )
    data = read(storage, persist_vision_attempt(storage, **kwargs))
    assert data["response"]["raw_text"] == raw
    assert data["validation"]["fields"] == []
    assert data["validation"]["error"] or data["validation"]["rejected"]


@pytest.mark.parametrize(
    "raw",
    ['{"contract_number":"Q-105","contract_number":"OTHER"}', '{"contract_number":NaN}'],
)
def test_ambiguous_or_non_json_response_preserved_as_failure(attempt, raw):
    storage, kwargs = attempt
    kwargs["response"] = LlmResponse(raw_text=raw, latency_ms=0)
    data = read(storage, persist_vision_attempt(storage, **kwargs))
    assert data["response"]["raw_text"] == raw
    assert data["validation"]["error"] == "invalid_json"
    assert data["validation"]["fields"] == []


@pytest.mark.parametrize("reason", ["length", "content_filter", "tool_calls", "unknown"])
def test_unfinished_answer_cannot_supply_candidates(attempt, reason):
    storage, kwargs = attempt
    kwargs["response"] = kwargs["response"].model_copy(update={"finish_reason": reason})
    data = read(storage, persist_vision_attempt(storage, **kwargs))
    assert data["response"]["finish_reason"] == reason
    assert data["validation"]["error"] == "incomplete_model_response"
    assert data["validation"]["fields"] == []


@pytest.mark.parametrize("limit", ["raw", "artifact"])
def test_oversized_payload_refused_without_truncation_or_storage(attempt, monkeypatch, limit):
    storage, kwargs = attempt
    name = "MAX_RAW_BYTES" if limit == "raw" else "MAX_ARTIFACT_BYTES"
    monkeypatch.setattr(f"qurylys.jobs.vision_artifacts.{name}", 4)
    with pytest.raises(ValueError, match="byte limit"):
        persist_vision_attempt(storage, **kwargs)
    assert not list(storage._tmp.glob("*.part"))
    assert not (storage._root / "originals").exists()


@pytest.mark.parametrize("failure", ["before_link", "after_link"])
def test_uncertain_promotion_keeps_destination_and_cleans_only_staging(
    attempt, monkeypatch, failure
):
    storage, kwargs = attempt
    promote = storage.promote
    destinations = []

    def fail(staged, area, key):
        destinations.append((area, key))
        if failure == "after_link":
            promote(staged, area, key)
        raise OSError("synthetic failed confirmation")

    monkeypatch.setattr(storage, "promote", fail)
    with pytest.raises(OSError, match="confirmation"):
        persist_vision_attempt(storage, **kwargs)
    assert storage.exists(*destinations[0]) is (failure == "after_link")
    if failure == "after_link":
        with storage.open(*destinations[0]) as stream:
            assert json.load(stream)["response"]["raw_text"] == kwargs["response"].raw_text
    assert not list(storage._tmp.glob("*.part"))


@pytest.mark.parametrize(
    "config",
    [
        ModelConfig(provider="hosted", model_id="x", model_version="v"),
        ModelConfig(provider="ollama", model_id="x"),
        ModelConfig(provider="ollama", model_id=" ", model_version="v"),
        ModelConfig(
            provider="ollama", model_id="x", model_version="v", extra={"api_key": "secret"}
        ),
    ],
)
def test_unsupported_or_unidentified_model_refused_before_storage(attempt, config):
    storage, kwargs = attempt
    kwargs["config"] = config
    with pytest.raises((ValueError, LlmCallError)):
        persist_vision_attempt(storage, **kwargs)
    assert not (storage._root / "originals").exists()


def load_attempt(storage, artifact, kwargs):
    return read_vision_attempt(
        storage,
        artifact,
        **{name: kwargs[name] for name in ("prepared", "source", "current", "config")},
    )


def replace_envelope(storage, artifact, content):
    # Synthetic corruption only; production originals are immutable.
    path = storage.local_path("originals", artifact.key)
    path.chmod(0o600)
    path.write_bytes(content)
    path.chmod(0o400)
    return replace(artifact, sha256=hashlib.sha256(content).hexdigest(), size_bytes=len(content))


def test_verified_read_recomputes_candidate_without_writes(attempt, monkeypatch):
    storage, kwargs = attempt
    artifact = persist_vision_attempt(storage, **kwargs)

    def forbidden(*args, **kwargs):
        pytest.fail("reader must not mutate storage")

    for method in ("stage", "promote", "discard", "delete"):
        monkeypatch.setattr(storage, method, forbidden)
    result = load_attempt(storage, artifact, kwargs)
    assert result.error is None
    assert result.fields[0].model_value == "Q-105"
    assert result.fields[0].requires_review is True
    assert result.fields[0].evidence.page_no == 1


@pytest.mark.parametrize("change", ["truncate", "append", "replace"])
def test_verified_read_rejects_corruption_against_trusted_reference(attempt, change):
    storage, kwargs = attempt
    artifact = persist_vision_attempt(storage, **kwargs)
    content = storage.local_path("originals", artifact.key).read_bytes()
    corrupted = {"truncate": content[:-1], "append": content + b" ", "replace": b"x" + content[1:]}
    replace_envelope(storage, artifact, corrupted[change])
    with pytest.raises(ValueError, match="integrity mismatch"):
        load_attempt(storage, artifact, kwargs)


@pytest.mark.parametrize("change", ["path", "attempt", "hash", "size", "bool_size", "oversize"])
def test_invalid_reference_refused_before_open(attempt, monkeypatch, change):
    storage, kwargs = attempt
    artifact = persist_vision_attempt(storage, **kwargs)
    changes = {
        "path": {"key": "../synthetic-private-original.pdf"},
        "attempt": {"attempt_id": uuid4()},
        "hash": {"sha256": "invalid"},
        "size": {"size_bytes": 0},
        "bool_size": {"size_bytes": True},
        "oversize": {"size_bytes": 16 * 1024 * 1024 + 1},
    }

    def forbidden(*args, **kwargs):
        pytest.fail("invalid reference must not open any file")

    monkeypatch.setattr(storage, "open", forbidden)
    with pytest.raises(ValueError, match="invalid vision artifact reference"):
        load_attempt(storage, replace(artifact, **changes[change]), kwargs)


@pytest.mark.parametrize(
    "change",
    [
        "artifact_version",
        "validation_version",
        "prompt_version",
        "source_version",
        "render_version",
        "publication",
        "attempt_id",
        "source",
        "binding_sha256",
        "request",
        "pages",
        "current_fields",
        "model_config",
        "validation",
        "response_extra",
        "response_type",
        "timestamp",
        "naive_timestamp",
        "missing",
        "extra",
    ],
)
def test_recomputed_hash_cannot_bypass_envelope_validation(attempt, change):
    storage, kwargs = attempt
    artifact = persist_vision_attempt(storage, **kwargs)
    data = read(storage, artifact)
    if change in (
        "artifact_version",
        "validation_version",
        "prompt_version",
        "source_version",
        "render_version",
        "publication",
        "attempt_id",
        "binding_sha256",
    ):
        data[change] = "unsupported-or-forged"
    elif change == "source":
        data["source"]["generation_id"] = str(uuid4())
    elif change == "request":
        data["request"]["images"][0]["page_no"] = 2
    elif change == "pages":
        data["pages"][0]["text"] = "FORGED source"
    elif change == "current_fields":
        data["current_fields"] = []
    elif change == "model_config":
        data["model_config"]["model_version"] = "different-version"
    elif change == "validation":
        data["validation"]["fields"][0]["requires_review"] = False
    elif change == "response_extra":
        data["response"]["unknown"] = "private-value"
    elif change == "response_type":
        data["response"]["latency_ms"] = False
    elif change == "timestamp":
        data["recorded_at"] = "private-not-a-date"
    elif change == "naive_timestamp":
        data["recorded_at"] = "2026-11-13T12:00:00"
    elif change == "missing":
        del data["response"]
    else:
        data["unknown"] = "private-value"
    artifact = replace_envelope(storage, artifact, json.dumps(data).encode())
    with pytest.raises(ValueError, match="invalid or stale vision artifact envelope") as exc:
        load_attempt(storage, artifact, kwargs)
    assert "private" not in str(exc.value)
    assert "Q-105" not in str(exc.value)


@pytest.mark.parametrize("change", ["generation", "field", "geometry", "request", "config"])
def test_fresh_caller_state_must_match_stored_snapshot(attempt, change):
    storage, kwargs = attempt
    artifact = persist_vision_attempt(storage, **kwargs)
    if change == "generation":
        kwargs["source"] = replace(kwargs["source"], generation_id=uuid4())
    elif change == "field":
        kwargs["current"] = [ExtractedField.not_found("contract_number", "string", "new reason")]
    elif change == "geometry":
        page = kwargs["prepared"].pages[0]
        page._segs[0] = replace(page._segs[0], bbox=(0, 0, 10, 10))
    elif change == "request":
        kwargs["prepared"].request.json_schema["required"].clear()
    else:
        kwargs["config"] = kwargs["config"].model_copy(update={"model_version": "changed"})
    with pytest.raises(ValueError, match="invalid or stale"):
        load_attempt(storage, artifact, kwargs)


@pytest.mark.parametrize(
    "raw", ["not JSON", '{"contract_number":NaN}', '{"contract_number":"A","contract_number":"B"}']
)
def test_invalid_raw_is_readable_but_still_supplies_no_candidates(attempt, raw):
    storage, kwargs = attempt
    kwargs["response"] = LlmResponse(
        raw_text=raw, parsed={"contract_number": "FORGED"}, latency_ms=1
    )
    artifact = persist_vision_attempt(storage, **kwargs)
    result = load_attempt(storage, artifact, kwargs)
    assert result.fields == []
    assert result.error == "invalid_json"


@pytest.mark.parametrize("content", [b"[]", b"{", b"\xff", b'{"x":1,"x":2}', b'{"x":NaN}'])
def test_malformed_envelope_has_private_safe_refusal(attempt, content):
    storage, kwargs = attempt
    artifact = persist_vision_attempt(storage, **kwargs)
    artifact = replace_envelope(storage, artifact, content)
    with pytest.raises(ValueError, match="invalid or stale vision artifact envelope"):
        load_attempt(storage, artifact, kwargs)


def test_reader_limits_one_snapshot_read_to_expected_size_plus_one(attempt, monkeypatch):
    storage, kwargs = attempt
    artifact = persist_vision_attempt(storage, **kwargs)
    original_open = storage.open
    calls = []

    class BoundedStream:
        def __enter__(self):
            self.stream = original_open("originals", artifact.key)
            return self

        def __exit__(self, *args):
            self.stream.close()

        def read(self, size):
            calls.append(size)
            return self.stream.read(size)

    monkeypatch.setattr(storage, "open", lambda *args: BoundedStream())
    assert load_attempt(storage, artifact, kwargs).fields
    assert calls == [artifact.size_bytes + 1]


def test_incomplete_response_stays_unpublishable_after_verified_read(attempt):
    storage, kwargs = attempt
    kwargs["response"] = kwargs["response"].model_copy(update={"finish_reason": "length"})
    artifact = persist_vision_attempt(storage, **kwargs)
    result = load_attempt(storage, artifact, kwargs)
    assert result.fields == []
    assert result.error == "incomplete_model_response"


def test_forged_raw_answer_cannot_reuse_persisted_validation(attempt):
    storage, kwargs = attempt
    artifact = persist_vision_attempt(storage, **kwargs)
    data = read(storage, artifact)
    data["response"]["raw_text"] = '{"contract_number":"FORGED"}'
    artifact = replace_envelope(storage, artifact, json.dumps(data).encode())
    with pytest.raises(ValueError, match="invalid or stale"):
        load_attempt(storage, artifact, kwargs)


def test_missing_artifact_never_falls_back_to_cached_candidates(attempt, monkeypatch):
    storage, kwargs = attempt
    artifact = persist_vision_attempt(storage, **kwargs)

    def missing(*args):
        raise FileNotFoundError("synthetic missing artifact")

    monkeypatch.setattr(storage, "open", missing)
    with pytest.raises(FileNotFoundError):
        load_attempt(storage, artifact, kwargs)


@pytest.mark.parametrize("mode", ["json_schema", "json_object"])
def test_compatible_response_metadata_survives_verified_read(attempt, mode):
    from qurylys.inference.openai_compat import OpenAICompatResponse

    storage, kwargs = attempt
    kwargs["config"] = kwargs["config"].model_copy(update={"extra": {"response_mode": mode}})
    kwargs["response"] = OpenAICompatResponse(
        **kwargs["response"].model_dump(), response_mode=mode, schema_fallback_used=False
    )
    artifact = persist_vision_attempt(storage, **kwargs)
    data = read(storage, artifact)
    assert data["response"]["response_mode"] == mode
    assert data["response"]["schema_fallback_used"] is False
    validation = read_vision_attempt(
        storage,
        artifact,
        **{k: v for k, v in kwargs.items() if k not in ("attempt_id", "response")},
    )
    assert validation.fields[0].model_value == "Q-105"


@pytest.mark.parametrize(
    "previous", ["vision-validation-1.1.0", "vision-validation-1.1.1", "vision-validation-1.1.2"]
)
def test_previous_role_validation_version_is_refused_without_rewriting(attempt, previous):
    storage, kwargs = attempt
    artifact = persist_vision_attempt(storage, **kwargs)
    data = read(storage, artifact)
    data["validation_version"] = previous
    artifact = replace_envelope(storage, artifact, json.dumps(data).encode())
    before = storage.local_path("originals", artifact.key).read_bytes()
    with pytest.raises(ValueError, match="invalid or stale vision artifact envelope"):
        load_attempt(storage, artifact, kwargs)
    assert storage.local_path("originals", artifact.key).read_bytes() == before
