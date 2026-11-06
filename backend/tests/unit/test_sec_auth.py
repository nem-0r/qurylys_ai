"""Finding #1: optional single-tenant bearer token on /api/*."""

import logging

import pytest
from fastapi.testclient import TestClient

from qurylys.api.main import app
from qurylys.core.config import Settings, get_settings


@pytest.fixture
def token_client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    s = Settings(api_token="s3cret-token")  # type: ignore[arg-type]
    monkeypatch.setattr("qurylys.api.auth.get_settings", lambda: s)
    return TestClient(app)


def test_api_requires_bearer_when_token_set(token_client: TestClient) -> None:
    r = token_client.get("/api/v1/projects")
    assert r.status_code == 401
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.headers["www-authenticate"] == "Bearer"
    assert r.headers.get("x-request-id")


@pytest.mark.parametrize(
    "header", ["Bearer wrong", "bearer", "Basic s3cret-token", "s3cret-token", "Bearer "]
)
def test_wrong_credentials_rejected(token_client: TestClient, header: str) -> None:
    r = token_client.get("/api/v1/projects", headers={"Authorization": header})
    assert r.status_code == 401


def test_correct_token_passes_auth(token_client: TestClient) -> None:
    # No DB in unit tests: anything but 401 proves the request got past the auth layer.
    r = token_client.get(
        "/api/v1/jobs/not-a-uuid", headers={"Authorization": "Bearer s3cret-token"}
    )
    assert r.status_code == 422


def test_health_endpoints_are_exempt(token_client: TestClient) -> None:
    assert token_client.get("/health").status_code == 200


def test_cors_preflight_not_blocked(token_client: TestClient) -> None:
    r = token_client.options(
        "/api/v1/projects",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert r.status_code == 200


def test_no_token_means_open_api() -> None:
    assert get_settings().api_token is None
    r = TestClient(app).get("/api/v1/jobs/not-a-uuid")
    assert r.status_code == 422


def test_startup_warning_when_unset_and_not_dev(caplog: pytest.LogCaptureFixture) -> None:
    from qurylys.api.auth import warn_if_unauthenticated

    with caplog.at_level(logging.WARNING):
        assert warn_if_unauthenticated(Settings(env="prod")) is True
        assert warn_if_unauthenticated(Settings(env="dev")) is False
        assert warn_if_unauthenticated(Settings(env="prod", api_token="x")) is False  # type: ignore[arg-type]


# --- finding #22: readiness is 503 when a dependency is down ---


def test_readiness_503_when_database_down(monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.exc import OperationalError

    import qurylys.api.main as main

    class _Boom:
        def connect(self) -> None:
            raise OperationalError("SELECT 1", {}, Exception("down"))

    monkeypatch.setattr(main, "database_state", lambda: "unavailable")
    monkeypatch.setattr(main, "_redis_ok", lambda: True)
    monkeypatch.setattr(main, "storage_state", lambda: "ok")
    monkeypatch.setattr(main, "qdrant_state", lambda: "disabled")
    r = TestClient(app).get("/health/ready")
    assert r.status_code == 503
    assert r.json() == {
        "status": "degraded",
        "database": "unavailable",
        "redis": "ok",
        "storage": "ok",
        "qdrant": "disabled",
    }


def test_readiness_503_when_redis_down(monkeypatch: pytest.MonkeyPatch) -> None:
    import qurylys.api.main as main

    monkeypatch.setattr(main, "storage_state", lambda: "ok")
    monkeypatch.setattr(main, "qdrant_state", lambda: "disabled")

    class _Conn:
        def __enter__(self) -> "_Conn":
            return self

        def __exit__(self, *a: object) -> None:
            return None

        def execute(self, *_a: object) -> None:
            return None

    class _Eng:
        def connect(self) -> _Conn:
            return _Conn()

    monkeypatch.setattr(main, "database_state", lambda: "ok")
    monkeypatch.setattr(main, "_redis_ok", lambda: False)
    r = TestClient(app).get("/health/ready")
    assert r.status_code == 503 and r.json()["redis"] == "unavailable"


def test_readiness_200_when_all_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    import qurylys.api.main as main

    monkeypatch.setattr(main, "storage_state", lambda: "ok")
    monkeypatch.setattr(main, "qdrant_state", lambda: "disabled")

    class _Conn:
        def __enter__(self) -> "_Conn":
            return self

        def __exit__(self, *a: object) -> None:
            return None

        def execute(self, *_a: object) -> None:
            return None

    class _Eng:
        def connect(self) -> _Conn:
            return _Conn()

    monkeypatch.setattr(main, "database_state", lambda: "ok")
    monkeypatch.setattr(main, "_redis_ok", lambda: True)
    monkeypatch.setattr(main, "_worker_liveness", lambda: {"workers": "ok", "beat": "ok"})
    r = TestClient(app).get("/health/ready")
    assert r.status_code == 200 and r.json()["status"] == "ok"
