import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from qurylys.api.errors import ApiProblem
from qurylys.api.main import app
from qurylys.api.pagination import decode_cursor, encode_cursor
from qurylys.documents.review import normalize_correction
from qurylys.documents.service import sanitize_filename

client = TestClient(app)


def test_cursor_roundtrip() -> None:
    ts, id_ = datetime(2026, 11, 3, 12, 0, tzinfo=UTC), uuid.uuid4()
    assert decode_cursor(encode_cursor(ts, id_)) == (ts, id_)


def test_bad_cursor_is_400() -> None:
    with pytest.raises(ApiProblem) as err:
        decode_cursor("not-a-cursor")
    assert err.value.status == 400


@pytest.mark.parametrize("name", ["", "   ", "x" * 121])
def test_project_name_validation_returns_problem_json(name: str) -> None:
    r = client.post("/api/v1/projects", json={"name": name})
    assert r.status_code == 422
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["status"] == 422
    assert body["type"].endswith("/validation-error")
    assert body["instance"] == "/api/v1/projects"
    assert body["errors"][0]["loc"][0] == "body"
    assert body["request_id"]


def test_unknown_route_is_problem_json_and_request_id_echoed() -> None:
    r = client.get("/api/v1/nope", headers={"X-Request-ID": "abc-123"})
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.headers["x-request-id"] == "abc-123"


def test_cors_allows_local_frontend() -> None:
    r = client.options(
        "/api/v1/projects",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"},
    )
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
    r = client.options(
        "/api/v1/projects",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in r.headers


@pytest.mark.parametrize(
    ("vtype", "raw", "expected"),
    [
        ("decimal", "1 250 000,50", "1250000.50"),
        ("decimal", "1250000", "1250000"),
        ("date", "2026-03-05", "2026-03-05"),
        ("currency", "kzt", "KZT"),
        ("string", "ТОО Қурылыс", "ТОО Қурылыс"),
    ],
)
def test_normalize_correction_ok(vtype: str, raw: str, expected: str) -> None:
    assert normalize_correction(vtype, raw) == expected


@pytest.mark.parametrize(
    ("vtype", "raw"),
    [
        ("decimal", "abc"),
        ("decimal", "NaN"),
        ("date", "05.03.2026"),
        ("currency", "тенге"),
        ("string", ""),
    ],
)
def test_normalize_correction_rejects(vtype: str, raw: str) -> None:
    with pytest.raises(ApiProblem) as err:
        normalize_correction(vtype, raw)
    assert err.value.status == 422


def test_sanitize_filename() -> None:
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("C:\\dir\\договор.pdf") == "договор.pdf"
    assert sanitize_filename("a\x00b\n.pdf") == "ab.pdf"
    assert sanitize_filename(None) == "document.pdf"
    assert len(sanitize_filename("x" * 1000)) == 255
