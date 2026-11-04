"""Explicit stale-correction regression on a synthetic review smoke project only.

Run from backend with its existing Python, -B, and a project ID from review-api-smoke.json.
No backend files, external services or models are used. Evidence stays under web/.smoke.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from qurylys.agents.model import ChatSettings
from qurylys.api.main import app
from qurylys.core.config import get_settings

assert ChatSettings().model_config_or_none() is None
project_id = sys.argv[1]
settings = get_settings()
token = settings.api_token
headers = {"Authorization": f"Bearer {token.get_secret_value()}"} if token else {}

with TestClient(app, headers=headers) as client:
    def request(method: str, path: str, body: dict | None = None) -> dict:
        response = client.request(method, f"/api/v1{path}", json=body)
        response.raise_for_status()
        return response.json()

    project = request("GET", f"/projects/{project_id}")
    assert project["name"] == "Review session web smoke (synthetic)"
    assert project["allow_hosted_llm"] is False

    def open_session() -> dict:
        findings = request("GET", f"/projects/{project_id}/findings")["items"]
        for finding in findings:
            if finding["category"] == "requires_review" and finding["status"] != "open":
                request("PATCH", f"/findings/{finding['id']}", {"status": "open", "expected_version": finding["version"], "comment": "Explicit synthetic review audit"})
        session = request("POST", f"/projects/{project_id}/reviews")
        assert session["pending"]["finding"]["category"] == "requires_review"
        return session

    def field_for(session: dict) -> tuple[str, dict]:
        ids = session["pending"]["finding"]["field_ids"]
        for document in request("GET", f"/projects/{project_id}/documents")["items"]:
            for field in request("GET", f"/documents/{document['id']}/fields")["fields"]:
                if field["id"] in ids and field["value_type"] == "decimal":
                    return document["id"], field
        raise AssertionError("Synthetic decimal field missing")

    def resume(session: dict, field_id: str, value: str):
        finding = session["pending"]["finding"]
        return client.post(f"/api/v1/reviews/{session['session_id']}/resume", json={
            "decision": "correct", "finding_id": finding["id"], "expected_version": finding["version"],
            "field_id": field_id, "corrected_value": value, "comment": "Explicit stale-correction audit on synthetic data",
            "expected_field_seq": finding["field_seqs"][field_id],
        })

    # A different review changes the effective field after the session interrupt.
    session = open_session()
    document_id, field = field_for(session)
    external = request("POST", f"/documents/{document_id}/fields/{field['id']}/reviews", {
        "action": "correct", "value": "200.02", "reason_code": "wrong_value", "expected_seq": field["review_seq"],
        "comment": "Synthetic competing reviewer",
    })
    response = resume(session, field["id"], "300.03")
    after = next(f for f in request("GET", f"/documents/{document_id}/fields")["fields"] if f["id"] == field["id"])
    lost_update = {
        "session_id": session["session_id"], "finding_id": session["pending"]["finding"]["id"],
        "field_id": field["id"], "displayed_review_seq": field["review_seq"],
        "competing_review_seq": external["seq"], "resume_status": response.status_code,
        "effective_value_after_stale_resume": after["current_value"], "final_review_seq": after["review_seq"],
    }
    assert response.status_code == 409 and after["current_value"] == "200.02", lost_update
    assert after["review_seq"] == external["seq"], lost_update

    # An intervening validation supersedes the pending finding. Correction must reject it.
    session = open_session()
    document_id, field = field_for(session)
    new_run = request("POST", f"/projects/{project_id}/validate")
    pending = session["pending"]["finding"]
    response = resume(session, field["id"], "400.04")
    after = next(f for f in request("GET", f"/documents/{document_id}/fields")["fields"] if f["id"] == field["id"])
    superseded = {
        "session_id": session["session_id"], "superseded_finding_id": pending["id"],
        "intervening_validation_run_id": new_run["id"], "resume_status": response.status_code,
        "effective_value_after_stale_resume": after["current_value"],
    }
    assert response.status_code == 409 and after["current_value"] == field["current_value"], superseded
    assert after["review_seq"] == field["review_seq"], superseded

    evidence = {"project_id": project_id, "transport": "production ASGI TestClient, real database", "lost_field_update": lost_update, "superseded_correction": superseded}
    output = Path(__file__).resolve().parents[1] / ".smoke" / "review-regression.json"
    output.write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence, indent=2))
