"""Findings #23 (credential masking) and #11 (generic 500 handler)."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from qurylys.api.errors import install_error_handlers
from qurylys.core.config import Settings, mask_url


def test_settings_repr_masks_url_credentials() -> None:
    s = Settings(
        database_url="postgresql+psycopg://u:hunter2@db:5432/x",
        redis_url="redis://:redispw@r:6379/0",
        hosted_llm_api_key="sk-secret",  # type: ignore[arg-type]
        api_token="tok-secret",  # type: ignore[arg-type]
    )
    text = repr(s) + str(s)
    for secret in ("hunter2", "redispw", "sk-secret", "tok-secret"):
        assert secret not in text
    assert "db:5432" in text  # host info is still useful


@pytest.mark.parametrize("url", ["not a url at all", "redis://:pw@h/0", "postgresql://u:pw@h/d"])
def test_mask_url_never_leaks_or_raises(url: str) -> None:
    assert "pw" not in mask_url(url).replace("not a url", "")


def _app() -> FastAPI:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("password=hunter2 INSERT INTO t VALUES ('secret doc text')")

    return app


def test_unhandled_exception_is_problem_json_without_internals() -> None:
    r = TestClient(_app(), raise_server_exceptions=False).get(
        "/boom", headers={"X-Request-ID": "req-123"}
    )
    assert r.status_code == 500
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["title"] == "Internal server error"
    assert body["request_id"] == "req-123"
    assert r.headers["x-request-id"] == "req-123"
    assert "hunter2" not in r.text and "secret doc text" not in r.text
    assert "RuntimeError" not in r.text and "Traceback" not in r.text


def test_unhandled_exception_logged_with_request_id_but_no_message(
    capsys: pytest.CaptureFixture[str],
) -> None:
    TestClient(_app(), raise_server_exceptions=False).get("/boom", headers={"X-Request-ID": "r-9"})
    out = capsys.readouterr()
    logged = out.out + out.err
    assert "r-9" in logged and "RuntimeError" in logged
    assert "hunter2" not in logged and "secret doc text" not in logged


# --- finding #9: global JSON body cap ---


def test_oversized_json_body_rejected_before_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    from qurylys.api.main import app
    from qurylys.core.config import Settings

    monkeypatch.setattr(
        "qurylys.api.upload_limit.get_settings", lambda: Settings(max_json_body_bytes=1000)
    )
    c = TestClient(app)
    r = c.post(
        "/api/v1/projects",
        content=b'{"name": "' + b"x" * 5000 + b'"}',
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 413 and r.json()["type"].endswith("/payload-too-large")

    def chunks():  # type: ignore[no-untyped-def]
        for _ in range(10):
            yield b"x" * 500

    r = c.post("/api/v1/projects", content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413
