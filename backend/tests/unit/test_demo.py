"""Synthetic demo URL safety, real HTTP transport contract, assertions and honest failures."""

import importlib.util
import json
from pathlib import Path

import httpx
import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "demo.py"
spec = importlib.util.spec_from_file_location("qurylys_synthetic_demo", SCRIPT)
assert spec and spec.loader
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


@pytest.mark.parametrize(
    "url",
    [
        "https://localhost:8001",
        "http://localhost:8000",
        "http://evil.test:8001",
        "http://127.0.0.1:8001@evil.test:8001",
        "http://user:SECRET@localhost:8001",
        "http://localhost:8001/api/v1?token=SECRET",
        "http://localhost:8001/private",
    ],
)
def test_api_target_is_strictly_loopback_without_credential_urls(url):
    with pytest.raises(demo.DemoError) as error:
        demo.api_base(url)
    assert "SECRET" not in str(error.value)


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:8001", "http://localhost:3100/api/v1", "http://[::1]:8001/"]
)
def test_primary_and_bff_origins_are_allowed(url):
    assert demo.api_base(url).endswith("/api/v1")


def test_exclusive_synthetic_artifacts_use_fresh_namespaces(tmp_path):
    first, a = demo.new_artifacts(tmp_path)
    second, b = demo.new_artifacts(tmp_path)
    assert first != second and a != b
    assert json.loads((a / "SYNTHETIC_DEMO.json").read_text())["synthetic"]
    demo.write_new(a / "immutable.json", {"original": True})
    with pytest.raises(FileExistsError):
        demo.write_new(a / "immutable.json", {"original": False})
    assert json.loads((a / "immutable.json").read_text())["original"]


def test_product_demo_exercises_real_transport_without_model_endpoints(monkeypatch):
    expected = json.loads((demo.PDFS / "contract_ru_boq.json").read_text())["expected"]
    expected_boq = json.loads((demo.PDFS / "boq_ru_grid.json").read_text())["expected_items"]
    state = {"seq": 0, "amount": "1120000.00", "validation": "initial", "uploads": 0}
    requests = []
    original_wait = demo.wait_job
    monkeypatch.setattr(
        demo,
        "wait_job",
        lambda api, job, timeout: original_wait(api, job, timeout=timeout, sleep=lambda _: None),
    )

    def handler(request):
        requests.append(request)
        path = request.url.path.removeprefix("/api/v1")
        if path == "/projects" and request.method == "POST":
            body = json.loads(request.content)
            assert body["name"].startswith("SYNTHETIC-DEMO-") and not body["allow_hosted_llm"]
            return httpx.Response(201, json={"id": "project"})
        if path == "/projects/project/documents":
            state["uploads"] += 1
            require_type = b"contract_ru_boq.pdf" if state["uploads"] == 1 else b"boq_ru_grid.pdf"
            assert require_type in request.content and request.headers.get("Idempotency-Key")
            kind = "contract" if state["uploads"] == 1 else "boq"
            return httpx.Response(202, json={"document_id": kind, "job_id": kind + "-job"})
        if path.startswith("/jobs/"):
            return httpx.Response(
                200,
                json={
                    "id": path.split("/")[-1],
                    "status": "COMPLETED",
                    "stages": [{"stage": "rules", "status": "succeeded"}],
                },
            )
        if path == "/documents/contract/fields":
            fields = []
            for name, value in expected.items():
                current = (
                    json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else value
                )
                if name == "total_amount":
                    current = state["amount"]
                fields.append(
                    {
                        "id": name,
                        "field_name": name,
                        "current_value": current,
                        "method": "rule",
                        "review_seq": state["seq"],
                        "validation_status": "ok" if state["amount"] == "1120000.00" else "warning",
                        "evidence_status": "located",
                        "evidence": [
                            {
                                "page_no": 1,
                                "bbox": [10, 20, 30, 40],
                                "page_width": 600,
                                "page_height": 800,
                            }
                        ],
                    }
                )
            return httpx.Response(200, json={"fields": fields})
        if path == "/documents/boq/boq-lines":
            return httpx.Response(200, json={"lines": expected_boq})
        if path == "/projects/project/validate":
            return httpx.Response(201, json={"id": "initial"})
        if path == "/projects/project/findings":
            return httpx.Response(
                200,
                json={
                    "run": {"id": state["validation"]},
                    "items": [{"rule_id": "compare.contract_boq_total.v1", "severity": "info"}],
                },
            )
        if path == "/documents/contract/fields/total_amount/reviews":
            body = json.loads(request.content)
            assert body["expected_seq"] == state["seq"]
            state["seq"] += 1
            receipt = {"seq": state["seq"]}
            if body["action"] == "correct":
                state["amount"] = body["value"]
                state["validation"] = "validation-" + str(state["seq"])
                receipt["revalidation"] = {"run_id": state["validation"], "status": "completed"}
            return httpx.Response(201, json=receipt)
        pytest.fail(f"Unexpected endpoint: {request.method} {path}")

    with httpx.Client(
        base_url="http://127.0.0.1:8001/api/v1/", transport=httpx.MockTransport(handler)
    ) as client:
        result = demo.product_demo(demo.Api(client), "SYNTHETIC-DEMO-test")
    assert result["checks"]["expected_contract_fields"] == 7
    assert result["checks"]["boq_items"] == 4
    assert result["checks"]["restored_status"] == "ok" and state["seq"] == 3
    assert all(
        "chat" not in str(request.url) and "research" not in str(request.url)
        for request in requests
    )


def test_failed_jobs_and_redirects_fail_without_exposing_response_or_credentials():
    def handler(request):
        return httpx.Response(503, json={"secret": "SECRET"})

    with httpx.Client(
        base_url="http://127.0.0.1:8001/api/v1/",
        headers={"Authorization": "Bearer SECRET"},
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(demo.DemoError) as error:
            demo.Api(client).json("GET", "/projects")
        assert "SECRET" not in str(error.value)
    with (
        httpx.Client(
            base_url="http://127.0.0.1:8001/api/v1/",
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"status": "FAILED"})),
        ) as client,
        pytest.raises(demo.DemoError, match="did not complete"),
    ):
        demo.wait_job(demo.Api(client), "job", timeout=1)
    requests = []

    def redirect(request):
        requests.append(request)
        return httpx.Response(307, headers={"Location": "https://external.test/"})

    with (
        httpx.Client(
            base_url="http://127.0.0.1:8001/api/v1/",
            follow_redirects=False,
            transport=httpx.MockTransport(redirect),
        ) as client,
        pytest.raises(demo.DemoError, match="HTTP 307"),
    ):
        demo.Api(client).json("GET", "/projects")
    assert len(requests) == 1


def test_processing_timeout_is_bounded():
    moment = [0.0]

    def sleep(seconds):
        moment[0] += seconds

    with (
        httpx.Client(
            base_url="http://127.0.0.1:8001/api/v1/",
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"status": "QUEUED"})),
        ) as client,
        pytest.raises(demo.DemoError, match="timed out"),
    ):
        demo.wait_job(demo.Api(client), "job", timeout=1, sleep=sleep, clock=lambda: moment[0])
    assert moment[0] == 1
