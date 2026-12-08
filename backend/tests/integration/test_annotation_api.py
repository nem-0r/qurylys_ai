"""Product annotation API on processed synthetic documents (datasets/synthetic)."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from conftest import BACKEND, make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker
from test_api_projects_documents import upload
from test_boq_pipeline import process_boq

from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration

SYNTHETIC = BACKEND.parent / "datasets" / "synthetic"
EVAL = "/api/v1/eval"

# Printed forms of contract_ru.json "expected" (what an annotator would copy from the PDF).
PRINTED = {
    "contract_number": "15/СМР-2025",
    "contract_date": "15.03.2025",
    "customer": "ТОО «Демо Строй»",
    "contractor": "АО «Тест Монтаж»",
    "total_amount": "1 250 000,00",
    "currency": "KZT",
    "completion_deadline": "31.12.2025",
}


def golden(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((SYNTHETIC / f"{name}.json").read_text(encoding="utf-8"))
    return data


def contract_labels(overrides: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    out = [
        {"field_name": f, "flag": "value", "raw_value": v, "evidence": {"page_no": 1}}
        for f, v in PRINTED.items()
    ]
    for item in out:
        if overrides and item["field_name"] in overrides:
            item.update(overrides[item["field_name"]])
            if item["flag"] != "value":
                item.pop("raw_value", None)
    return out


def make_task(
    client: TestClient,
    project_id: str,
    docs: list[str],
    schema: str,
    mode: str = "blind",
    **kw: Any,
) -> dict[str, Any]:
    r = client.post(
        f"{EVAL}/tasks",
        json={
            "name": "pilot",
            "project_id": project_id,
            "document_ids": docs,
            "schema": schema,
            "mode": mode,
            "guideline_version": "ag-1",
            **kw,
        },
    )
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def assign(client: TestClient, task: str, doc: str, a: str = "ann-a", b: str = "ann-b") -> None:
    for name, role in ((a, "A"), (b, "B")):
        r = client.post(
            f"{EVAL}/tasks/{task}/assignments",
            json={"document_id": doc, "annotator": name, "role": role},
        )
        assert r.status_code == 201, r.text


def post_labels(
    client: TestClient,
    task: str,
    doc: str,
    annotator: str,
    role: str,
    labels: list[dict[str, Any]],
    submit: bool = True,
) -> Any:
    return client.post(
        f"{EVAL}/tasks/{task}/documents/{doc}/labels",
        json={"annotator": annotator, "role": role, "labels": labels, "submit": submit},
    )


def expected_basis(
    sf: sessionmaker[Session], task_id: str, unit: dict[str, Any]
) -> dict[str, str | None]:
    from qurylys.annotation import service

    with sf() as db:
        state = service.load_state(db, service.get_task(db, uuid.UUID(task_id)))
        head = state.docs[uuid.UUID(unit["document_id"])].units.get(
            (unit["field_name"], unit.get("line_key", ""))
        )
        return {
            "a_id": str(head.a.id) if head and head.a else None,
            "b_id": str(head.b.id) if head and head.b else None,
            "adjudication_id": str(head.adjudication.id) if head and head.adjudication else None,
        }


def process_contract(
    client: TestClient, project_id: str, sf: sessionmaker[Session], storage: LocalStorage, name: str
) -> str:
    doc_id, _ = process_boq(client, project_id, sf, storage, name, doc_type="contract")
    return doc_id


def assert_problem(r: Any, status: int, slug: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    body: dict[str, Any] = r.json()
    assert body["type"].endswith("/" + slug), body
    return body


def test_full_contract_flow(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    d2 = process_contract(client, project_id, session_factory, storage, "contract_ru_boq")
    task = make_task(client, project_id, [d1, d2], "contract_v1")
    tid = task["id"]
    assert task["schema"] == "contract_v1" and task["mode"] == "blind"
    assert task["progress"] == {
        "docs": 2, "labelled_by_A": 0, "labelled_by_B": 0, "disputed": 0, "resolved": 0,
    }  # fmt: skip
    assign(client, tid, d1)
    assign(client, tid, d2)

    # form: blind, empty so far
    form = client.get(
        f"{EVAL}/tasks/{tid}/documents/{d1}/form", params={"annotator": "ann-a", "role": "A"}
    ).json()
    assert form["labels"] == [] and form["submitted"] is False and form["system"] is None
    assert form["fields"][0]["name"] == "contract_number"

    # draft save then incomplete submit is rejected with the missing list
    r = post_labels(client, tid, d1, "ann-a", "A", contract_labels()[:3], submit=False)
    assert r.status_code == 201 and len(r.json()["saved"]) == 3 and r.json()["submitted"] is False
    r = post_labels(client, tid, d1, "ann-a", "A", [], submit=True)
    body = assert_problem(r, 422, "incomplete-submission")
    assert "contractor" in body["missing"]
    # re-saving identical draft content appends nothing (no churn)
    r = post_labels(client, tid, d1, "ann-a", "A", contract_labels()[:3], submit=False)
    assert r.json()["saved"] == []

    # A submits everything on d1; B disagrees on customer; B marks currency ambiguous on d2
    assert post_labels(client, tid, d1, "ann-a", "A", contract_labels()).json()["submitted"] is True
    b_over = {"customer": {"raw_value": "ТОО «Другая Компания»"}}
    assert post_labels(client, tid, d1, "ann-b", "B", contract_labels(b_over)).status_code == 201
    d2_printed = {
        "total_amount": {"raw_value": "1 120 000,00"},
        "contract_number": {"raw_value": golden("contract_ru_boq")["expected"]["contract_number"]},
    }
    assert (
        post_labels(client, tid, d2, "ann-a", "A", contract_labels(d2_printed)).status_code == 201
    )
    d2_b = {**d2_printed, "currency": {"flag": "ambiguous"}}
    assert post_labels(client, tid, d2, "ann-b", "B", contract_labels(d2_b)).status_code == 201
    # d2 currency: A=value, B=ambiguous -> disputed as well
    disputes = client.get(f"{EVAL}/tasks/{tid}/disputes").json()
    assert {(x["unit"]["document_id"], x["unit"]["field_name"]) for x in disputes} == {
        (d1, "customer"),
        (d2, "currency"),
    }
    cust = next(x for x in disputes if x["unit"]["field_name"] == "customer")
    assert cust["a"]["canonical_value"] != cust["b"]["canonical_value"]
    assert cust["a"]["evidence"] == {"page_no": 1, "bbox": None, "text": None}

    detail = client.get(f"{EVAL}/tasks/{tid}").json()
    assert detail["progress"]["disputed"] == 2 and detail["progress"]["resolved"] == 0
    assert {d["status"] for d in detail["documents"]} == {"disputed"}

    # scoring while disputes are open: gold incomplete, disputed counted, not scored
    run = client.post(f"{EVAL}/tasks/{tid}/score", json={}).json()
    assert run["gold_complete"] is False and "gold_incomplete" in run["result"]["warnings"]
    cust_m = run["result"]["groups"]["rule"]["fields"]["customer"]
    assert cust_m["disputed"] == 2 - 1 and cust_m["n"] == 1  # d1 disputed, d2 scored

    # adjudication: annotators cannot adjudicate; rationale is mandatory; only disputed units
    unit_cust = {"document_id": d1, "field_name": "customer", "line_key": ""}
    adj = {"expected_basis": expected_basis(session_factory, tid, unit_cust),
           "annotator": "ann-a", "unit": unit_cust, "flag": "value",
           "raw_value": PRINTED["customer"], "rationale": "see p.1 header"}  # fmt: skip
    assert_problem(
        client.post(f"{EVAL}/tasks/{tid}/adjudications", json=adj), 409, "adjudicator-conflict"
    )
    adj["annotator"] = "boss"
    assert (
        client.post(f"{EVAL}/tasks/{tid}/adjudications", json={**adj, "rationale": " "}).status_code
        == 422
    )
    r = client.post(f"{EVAL}/tasks/{tid}/adjudications", json=adj)
    assert r.status_code == 201 and r.json()["role"] == "adjudicator" and r.json()["submitted"]
    not_disputed = {**adj, "unit": {**unit_cust, "field_name": "currency"}}
    not_disputed["expected_basis"] = expected_basis(session_factory, tid, not_disputed["unit"])
    assert_problem(
        client.post(f"{EVAL}/tasks/{tid}/adjudications", json=not_disputed),
        409,
        "unit-not-disputed",
    )
    adj2 = {**adj, "unit": {"document_id": d2, "field_name": "currency", "line_key": ""},
            "flag": "value", "raw_value": "KZT", "rationale": "tenge printed in 3.1"}  # fmt: skip
    adj2["expected_basis"] = expected_basis(session_factory, tid, adj2["unit"])
    assert client.post(f"{EVAL}/tasks/{tid}/adjudications", json=adj2).status_code == 201
    assert client.get(f"{EVAL}/tasks/{tid}/disputes").json() == []
    detail = client.get(f"{EVAL}/tasks/{tid}").json()
    assert detail["progress"] == {
        "docs": 2, "labelled_by_A": 2, "labelled_by_B": 2, "disputed": 0, "resolved": 2,
    }  # fmt: skip

    # agreement: customer 1/2 agreed, currency kappa defined on the 2 categorical pairs
    agr = {f["field_name"]: f for f in client.get(f"{EVAL}/tasks/{tid}/agreement").json()["fields"]}
    assert agr["customer"]["n"] == 2 and agr["customer"]["agreed"] == 1
    assert agr["contract_number"]["percent"] == 1.0
    assert "kappa" in agr["currency"] and agr["not_present_decision"]["n"] == 14

    # final score: every unit is gold; metrics tie back to the golden JSON
    run = client.post(f"{EVAL}/tasks/{tid}/score", json={"method_filter": "rule"}).json()
    assert run["gold_complete"] is True and run["result"]["gold_complete"] is True
    assert run["normalization_sha256"] and run["matching_version"] and run["normalization_version"]
    assert set(run["run_ids"]) == {d1, d2}
    fields = run["result"]["groups"]["rule"]["fields"]
    assert run["result"]["docs_scored"] == 2 and run["result"]["assisted_biased"] is False
    for name, m in fields.items():
        assert m["n"] == 2, name
        assert m["tp"] + m["fp"] + m["fn"] + m["tn"] == 2, name
        assert m["ci95"]["accuracy"][0] <= m["accuracy"] <= m["ci95"]["accuracy"][1]
    # the rule extractor reproduces the golden JSON for the plain synthetic contract
    exp1 = golden("contract_ru")["expected"]
    assert exp1["contract_number"] == PRINTED["contract_number"]
    assert fields["contract_number"]["tp"] == 2 and fields["contract_date"]["tp"] == 2
    assert fields["total_amount"]["tp"] == 2  # 1 250 000 and 1 120 000 match both goldens
    assert fields["currency"]["tp"] == 2
    assert fields["customer"]["tp"] + fields["customer"]["fp"] == 2

    scores = client.get(f"{EVAL}/tasks/{tid}/scores").json()
    assert scores[0]["id"] == run["id"] and len(scores) == 2
    empty = client.post(f"{EVAL}/tasks/{tid}/score", json={"method_filter": "rule+llm"}).json()
    assert empty["result"]["docs_scored"] == 0 and empty["result"]["docs_filtered_out"] == 2
    assert "nothing_scored" in empty["result"]["warnings"]

    # export: JSONL, local only
    ex = client.get(f"{EVAL}/tasks/{tid}/export")
    assert ex.headers["content-type"].startswith("application/x-ndjson")
    lines = [json.loads(x) for x in ex.text.splitlines()]
    assert lines[0]["type"] == "meta" and lines[0]["gold_complete"] is True
    gold = [x for x in lines if x["type"] == "gold"]
    assert len(gold) == 14 and {x["status"] for x in gold} <= {"agreed", "adjudicated"}
    cust_gold = next(x for x in gold if x["document_id"] == d1 and x["field_name"] == "customer")
    assert cust_gold["status"] == "adjudicated"

    listed = client.get(f"{EVAL}/tasks", params={"project_id": project_id}).json()
    assert [t["id"] for t in listed] == [tid]
    assert client.get(f"{EVAL}/tasks", params={"project_id": str(uuid.uuid4())}).json() == []


def test_labels_and_scores_are_append_only_in_the_database(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    tid = make_task(client, project_id, [d1], "contract_v1")["id"]
    assign(client, tid, d1)
    assert post_labels(client, tid, d1, "ann-a", "A", contract_labels()).status_code == 201
    client.post(f"{EVAL}/tasks/{tid}/score", json={})
    # a correction appends a superseding row; the old row is untouched
    corrected = contract_labels({"currency": {"raw_value": "USD"}})
    r = post_labels(client, tid, d1, "ann-a", "A", corrected)
    (saved,) = r.json()["saved"]
    assert saved["supersedes_id"] is not None and saved["canonical_value"] == "USD"
    with session_factory() as s:
        assert s.execute(text("SELECT count(*) FROM annotation_label")).scalar_one() == 8
    for stmt in (
        "UPDATE annotation_label SET raw_value = 'x'",
        "UPDATE annotation_label SET comment = 'x'",
        "DELETE FROM annotation_label",
        "UPDATE annotation_score_run SET gold_complete = true",
        "DELETE FROM annotation_score_run",
    ):
        with session_factory() as s, pytest.raises(DBAPIError, match="append-only"):
            s.execute(text(stmt))
            s.commit()
    # CHECK constraints: adjudicator rationale, enum flag
    with session_factory() as s, pytest.raises(DBAPIError):
        s.execute(
            text(
                "INSERT INTO annotation_label (id, task_id, document_id, annotator, role,"
                " field_name,"
                " flag, mode, guideline_version, normalization_version, submitted)"
                " SELECT gen_random_uuid(), task_id, document_id, 'x', 'adjudicator', 'currency',"
                " 'not_present', 'blind', 'ag-1', '1', true FROM annotation_label LIMIT 1"
            )
        )
        s.commit()


def test_blind_form_never_leaks_system_values(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    contract = process_contract(client, project_id, session_factory, storage, "contract_ru")
    boq, _ = process_boq(client, project_id, session_factory, storage, "boq_ru_grid")
    # the system really extracted these (positive control through the product API)
    fields = client.get(f"/api/v1/documents/{contract}/fields").json()["fields"]
    extracted = {f["field_name"]: f for f in fields}
    assert extracted["contract_number"]["raw_value"]
    lines = client.get(f"/api/v1/documents/{boq}/boq-lines").json()["lines"]
    assert lines and lines[0]["description"]

    secrets: list[str] = []
    for f in fields:
        secrets += [v for v in (f["raw_value"], f.get("normalized_value")) if isinstance(v, str)]
    for ln in lines:
        secrets += [v for v in (ln["description"], ln["line_total_raw"]) if isinstance(v, str)]
    secrets = [s for s in secrets if len(s) >= 4]
    assert any("Разработка грунта" in s for s in secrets)

    def payloads(mode: str) -> tuple[str, str]:
        ct = make_task(client, project_id, [contract], "contract_v1", mode)["id"]
        bt = make_task(client, project_id, [boq], "boq_v1", mode)["id"]
        assign(client, ct, contract)
        assign(client, bt, boq)
        cf = client.get(
            f"{EVAL}/tasks/{ct}/documents/{contract}/form",
            params={"annotator": "ann-a", "role": "A"},
        )
        bf = client.get(
            f"{EVAL}/tasks/{bt}/documents/{boq}/form", params={"annotator": "ann-a", "role": "A"}
        )
        assert cf.status_code == bf.status_code == 200
        return cf.text, bf.text

    blind_contract, blind_boq = payloads("blind")
    for body in (blind_contract, blind_boq):
        assert json.loads(body)["system"] is None
        assert "boq_lines" not in body and "extraction_run_id" not in body
        for secret in secrets:
            assert secret not in body, secret
    # task detail / listing in blind mode carry no extraction values either
    for t in client.get(f"{EVAL}/tasks").json():
        assert not any(s in json.dumps(t, ensure_ascii=False) for s in secrets)

    # positive control: assisted mode DOES show them (so the blind assertions are meaningful)
    assisted_contract, assisted_boq = payloads("assisted")
    sys_c = json.loads(assisted_contract)["system"]
    assert {f["field_name"] for f in sys_c["fields"]} >= {"contract_number", "total_amount"}
    sys_b = json.loads(assisted_boq)["system"]
    assert any("Разработка грунта" in (ln["description"] or "") for ln in sys_b["boq_lines"])


def test_boq_flow_with_sampled_pages_and_line_matching(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    boq, _ = process_boq(client, project_id, session_factory, storage, "boq_ru_grid")
    task = make_task(client, project_id, [boq], "boq_v1", boq_sample_pages=2)
    tid = task["id"]
    detail = client.get(f"{EVAL}/tasks/{tid}").json()
    assert detail["documents"][0]["sampled_pages"] == [1]  # 1-page synthetic document, K=2
    assert detail["documents"][0]["pages"] == 1
    assign(client, tid, boq)

    items = golden("boq_ru_grid")["expected_items"]
    pdf_unit = {"м3": "м3", "куб.м": "куб.м", "т": "т"}

    def lines_for(wrong_qty_on: str | None) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for n, it in enumerate(items, start=1):
            key = f"p1:r{n}"
            values = {
                "row_kind": "item",
                "item_code": it["item_code"],
                "description": it["description"],
                "unit": pdf_unit.get(it["unit_raw"], it["unit_raw"]),
                "quantity": it["quantity"],
                "unit_price": it["unit_price"],
                "line_total": it["line_total"],
            }
            if key == wrong_qty_on:
                values["quantity"] = "999"
            out += [
                {"field_name": f, "line_key": key, "flag": "value", "raw_value": v,
                 "evidence": {"page_no": 1, "bbox": [10, 10 + n, 500, 20 + n]}}
                for f, v in values.items()
            ]  # fmt: skip
        return out

    # a label outside the sampled pages / bad line key / contract-style key is rejected
    bad = lines_for(None)[:1]
    bad[0]["line_key"] = "p2:r1"
    assert_problem(
        post_labels(client, tid, boq, "ann-a", "A", bad, submit=False), 422, "invalid-label"
    )
    bad[0]["line_key"] = ""
    assert_problem(
        post_labels(client, tid, boq, "ann-a", "A", bad, submit=False), 422, "invalid-label"
    )
    # incomplete line (missing fields) cannot be submitted
    partial = lines_for(None)[:3]
    assert_problem(
        post_labels(client, tid, boq, "ann-a", "A", partial), 422, "incomplete-submission"
    )

    assert post_labels(client, tid, boq, "ann-a", "A", lines_for(None)).status_code == 201
    assert post_labels(client, tid, boq, "ann-b", "B", lines_for("p1:r2")).status_code == 201
    disputes = client.get(f"{EVAL}/tasks/{tid}/disputes").json()
    assert [(d["unit"]["field_name"], d["unit"]["line_key"]) for d in disputes] == [
        ("quantity", "p1:r2")
    ]
    adj = {"expected_basis": expected_basis(session_factory, tid, disputes[0]["unit"]),
           "annotator": "boss", "unit": disputes[0]["unit"], "flag": "value",
           "raw_value": items[1]["quantity"], "rationale": "table cell, p.1"}  # fmt: skip
    assert client.post(f"{EVAL}/tasks/{tid}/adjudications", json=adj).status_code == 201

    run = client.post(f"{EVAL}/tasks/{tid}/score", json={}).json()
    group = run["result"]["groups"]["rule"]
    assert run["gold_complete"] is True
    lines = group["lines"]
    assert lines["gold_lines"] == 4 and lines["matched"] == 4
    assert lines["line_recall"] == 1.0 and lines["matched_by_item_code"] == 4
    for col in ("item_code", "description", "unit", "quantity", "unit_price", "line_total"):
        m = group["fields"][col]
        assert m["n"] == 4 and m["tp"] + m["fp_wrong"] + m["fn"] == 4, col
    assert group["fields"]["quantity"]["tp"] == 4 and group["fields"]["line_total"]["tp"] == 4
    assert group["fields"]["unit"]["tp"] == 4  # куб.м normalised like the product does
    agr = {f["field_name"]: f for f in client.get(f"{EVAL}/tasks/{tid}/agreement").json()["fields"]}
    assert agr["quantity"]["n"] == 4 and agr["quantity"]["agreed"] == 3
    assert agr["unit"]["kappa"] is None or agr["unit"]["kappa"] <= 1.0


def test_assisted_task_scores_are_flagged_biased(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    tid = make_task(client, project_id, [d1], "contract_v1", "assisted")["id"]
    assign(client, tid, d1)
    run = client.post(f"{EVAL}/tasks/{tid}/score", json={}).json()
    assert run["mode"] == "assisted" and run["result"]["assisted_biased"] is True
    assert "assisted_labels_biased" in run["result"]["warnings"]
    labels = post_labels(client, tid, d1, "ann-a", "A", contract_labels()).json()["saved"]
    assert {x["mode"] for x in labels} == {"assisted"}


def test_validation_and_problem_json_errors(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    other = client.post("/api/v1/projects", json={"name": "other"}).json()["id"]
    foreign = upload(client, other, make_pdf("x"), "x.pdf").json()["document_id"]

    base = {"name": "t", "document_ids": [d1], "schema": "contract_v1", "mode": "blind"}
    # unknown project / project-document mismatch / unknown document / duplicate / empty set
    assert_problem(
        client.post(f"{EVAL}/tasks", json={**base, "project_id": str(uuid.uuid4())}),
        404,
        "not-found",
    )
    body = assert_problem(
        client.post(
            f"{EVAL}/tasks", json={**base, "project_id": project_id, "document_ids": [foreign]}
        ),
        422,
        "document-project-mismatch",
    )
    assert body["document_ids"] == [foreign]
    assert_problem(
        client.post(
            f"{EVAL}/tasks",
            json={**base, "project_id": project_id, "document_ids": [str(uuid.uuid4())]},
        ),
        422,
        "document-project-mismatch",
    )
    assert_problem(
        client.post(
            f"{EVAL}/tasks", json={**base, "project_id": project_id, "document_ids": [d1, d1]}
        ),
        422,
        "duplicate-documents",
    )
    assert_problem(
        client.post(f"{EVAL}/tasks", json={**base, "project_id": project_id, "document_ids": []}),
        422,
        "validation-error",
    )
    assert_problem(
        client.post(f"{EVAL}/tasks", json={**base, "project_id": project_id, "schema": "nope"}),
        422,
        "validation-error",
    )
    # contract document cannot be used with the BoQ schema
    assert_problem(
        client.post(f"{EVAL}/tasks", json={**base, "project_id": project_id, "schema": "boq_v1"}),
        422,
        "document-type-mismatch",
    )

    tid = make_task(client, project_id, [d1], "contract_v1")["id"]
    assert_problem(client.get(f"{EVAL}/tasks/{uuid.uuid4()}"), 404, "not-found")
    assert_problem(
        client.get(f"{EVAL}/tasks/{tid}/export".replace(tid, str(uuid.uuid4()))), 404, "not-found"
    )
    # not assigned -> 403 on form and labels
    q = {"annotator": "ghost", "role": "A"}
    assert_problem(
        client.get(f"{EVAL}/tasks/{tid}/documents/{d1}/form", params=q), 403, "not-assigned"
    )
    assert_problem(
        post_labels(client, tid, d1, "ghost", "A", contract_labels()), 403, "not-assigned"
    )
    assert_problem(
        client.get(f"{EVAL}/tasks/{tid}/documents/{d1}/form", params={**q, "role": "Z"}),
        422,
        "invalid-role",
    )
    # document outside the task
    assert_problem(
        client.post(
            f"{EVAL}/tasks/{tid}/assignments",
            json={"document_id": foreign, "annotator": "a", "role": "A"},
        ),
        404,
        "document-not-in-task",
    )
    # role / annotator uniqueness
    a = {"document_id": d1, "annotator": "ann-a", "role": "A"}
    assert client.post(f"{EVAL}/tasks/{tid}/assignments", json=a).status_code == 201
    assert_problem(
        client.post(f"{EVAL}/tasks/{tid}/assignments", json={**a, "annotator": "other"}),
        409,
        "role-taken",
    )
    assert_problem(
        client.post(f"{EVAL}/tasks/{tid}/assignments", json={**a, "role": "B"}),
        409,
        "annotator-already-assigned",
    )
    assert (
        client.post(
            f"{EVAL}/tasks/{tid}/assignments", json={**a, "annotator": "  ", "role": "B"}
        ).status_code
        == 422
    )

    # label validation
    def one(**kw: Any) -> Any:
        label = {"field_name": "currency", "flag": "value", "raw_value": "KZT", **kw}
        return post_labels(client, tid, d1, "ann-a", "A", [label], submit=False)

    assert_problem(one(field_name="bogus"), 422, "invalid-label")
    assert_problem(one(line_key="p1:r1"), 422, "invalid-label")
    assert_problem(one(raw_value=""), 422, "invalid-label")
    assert_problem(one(raw_value="   "), 422, "invalid-label")
    assert_problem(one(evidence={"page_no": 5}), 422, "invalid-label")  # 1-page document
    assert_problem(one(evidence={"page_no": 1, "bbox": [9, 9, 1, 1]}), 422, "validation-error")
    assert_problem(one(flag="maybe"), 422, "validation-error")
    assert one().status_code == 201
    dup = post_labels(client, tid, d1, "ann-a", "A", [
        {"field_name": "currency", "flag": "not_present"},
        {"field_name": "currency", "flag": "ambiguous"},
    ], submit=False)  # fmt: skip
    assert_problem(dup, 422, "invalid-label")
    # not_present drops any raw value
    r = one(flag="not_present", raw_value="KZT")
    assert r.json()["saved"][0]["raw_value"] is None
    assert_problem(client.post(f"{EVAL}/tasks/{tid}/adjudications", json={
        "expected_basis": {"a_id": None, "b_id": None, "adjudication_id": None},
        "annotator": "boss", "unit": {"document_id": d1, "field_name": "currency"},
        "flag": "value", "raw_value": "KZT", "rationale": "x",
    }), 409, "unit-not-disputed")  # fmt: skip


def test_value_validation_comments_and_export(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    tid = make_task(client, project_id, [d1], "contract_v1")["id"]
    assign(client, tid, d1)

    # "вчера" as a date is rejected, for drafts as well; the whole request saves nothing
    bad = contract_labels(
        {
            "contract_date": {"raw_value": "вчера"},
            "total_amount": {"raw_value": "много"},
            "currency": {"raw_value": "рупии подряд 1"},
            "completion_deadline": {"raw_value": "скоро"},
        }
    )
    for submit in (False, True):
        body = assert_problem(
            post_labels(client, tid, d1, "ann-a", "A", bad, submit=submit), 422, "invalid-label"
        )
        errors = {e["field_name"]: e["code"] for e in body["errors"]}
        assert errors == {
            "contract_date": "invalid-date",
            "total_amount": "invalid-amount",
            "currency": "invalid-currency",
            "completion_deadline": "invalid-deadline",
        }
        assert all(e["line_key"] == "" and e["message"] for e in body["errors"])
    form = client.get(
        f"{EVAL}/tasks/{tid}/documents/{d1}/form", params={"annotator": "ann-a", "role": "A"}
    ).json()
    assert form["labels"] == []

    # not_present / ambiguous need no value (even with an unparseable one, it is dropped)
    ok = post_labels(
        client, tid, d1, "ann-a", "A",
        [{"field_name": "contract_date", "flag": "ambiguous", "raw_value": "вчера",
          "comment": "  две даты на стр. 1  "}],
        submit=False,
    )  # fmt: skip
    assert ok.status_code == 201
    assert ok.json()["saved"][0]["comment"] == "две даты на стр. 1"

    # KK/RU forms accepted; comment survives, and changing only the comment appends a row
    kk = contract_labels(
        {
            "contract_date": {"raw_value": "2025 жылғы 15 наурыз", "comment": "kk"},
            "currency": {"raw_value": "₸"},
            "completion_deadline": {"raw_value": "90 күнтізбелік күн"},
            "total_amount": {"raw_value": "1 250 000,50"},
        }
    )
    r = post_labels(client, tid, d1, "ann-a", "A", kk)
    assert r.status_code == 201, r.text
    saved = {x["field_name"]: x for x in r.json()["saved"]}
    assert saved["contract_date"]["canonical_value"] == "2025-03-15"
    assert saved["contract_date"]["comment"] == "kk"
    assert saved["currency"]["canonical_value"] == "KZT"
    assert saved["completion_deadline"]["canonical_value"] == "DUR:90:D:calendar"
    kk2 = [dict(x) for x in kk]
    kk2[1]["comment"] = "changed"
    again = post_labels(client, tid, d1, "ann-a", "A", kk2)
    (changed,) = again.json()["saved"]
    assert changed["field_name"] == "contract_date" and changed["comment"] == "changed"

    # too long comment -> validation-error
    long_c = contract_labels({"customer": {"comment": "x" * 2001}})
    assert_problem(post_labels(client, tid, d1, "ann-a", "A", long_c), 422, "validation-error")

    # B disagrees on customer with a comment; adjudicator (with comment) appears in dispute + export
    assign_b = contract_labels({"customer": {"raw_value": "ТОО «Иное»", "comment": "B note"}})
    assert post_labels(client, tid, d1, "ann-b", "B", assign_b).status_code == 201
    (dispute,) = [
        x
        for x in client.get(f"{EVAL}/tasks/{tid}/disputes").json()
        if x["unit"]["field_name"] == "customer"
    ]
    assert dispute["b"]["comment"] == "B note" and dispute["a"]["comment"] is None
    unit = dispute["unit"]
    adj = {"expected_basis": expected_basis(session_factory, tid, unit),
           "annotator": "boss", "unit": unit, "flag": "value", "raw_value": "ТОО «Демо Строй»",
           "rationale": "header", "comment": "checked scan"}  # fmt: skip
    r = client.post(f"{EVAL}/tasks/{tid}/adjudications", json=adj)
    assert r.status_code == 201 and r.json()["comment"] == "checked scan"

    lines = [json.loads(x) for x in client.get(f"{EVAL}/tasks/{tid}/export").text.splitlines()]
    gold = {x["field_name"]: x for x in lines if x["type"] == "gold"}
    assert {(c["role"], c["comment"]) for c in gold["customer"]["comments"]} >= {
        ("B", "B note"),
        ("adjudicator", "checked scan"),
    }
    assert gold["contract_date"]["comments"] == [
        {"role": "A", "annotator": "ann-a", "comment": "changed"}
    ]
    assert gold["currency"]["comments"] == []


def test_adjudication_value_is_validated(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    tid = make_task(client, project_id, [d1], "contract_v1")["id"]
    assign(client, tid, d1)
    assert post_labels(client, tid, d1, "ann-a", "A", contract_labels()).status_code == 201
    b = contract_labels({"contract_date": {"raw_value": "16.03.2025"}})
    assert post_labels(client, tid, d1, "ann-b", "B", b).status_code == 201
    unit = {"document_id": d1, "field_name": "contract_date", "line_key": ""}
    r = client.post(
        f"{EVAL}/tasks/{tid}/adjudications",
        json={"expected_basis": expected_basis(session_factory, tid, unit),
           "annotator": "boss", "unit": unit, "flag": "value", "raw_value": "вчера",
              "rationale": "x"},
    )  # fmt: skip
    body = assert_problem(r, 422, "invalid-label")
    assert body["errors"][0]["code"] == "invalid-date"


def test_single_annotator_task_flow(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    task = make_task(client, project_id, [d1], "contract_v1", annotators_required=1)
    tid = task["id"]
    assert task["annotators_required"] == 1
    # role B is rejected, role A is fine
    r = client.post(
        f"{EVAL}/tasks/{tid}/assignments",
        json={"document_id": d1, "annotator": "ann-b", "role": "B"},
    )
    assert_problem(r, 422, "single-annotator-task")
    r = client.post(
        f"{EVAL}/tasks/{tid}/assignments",
        json={"document_id": d1, "annotator": "ann-a", "role": "A"},
    )
    assert r.status_code == 201, r.text
    assert client.get(f"{EVAL}/tasks/{tid}").json()["progress"]["resolved"] == 0

    assert post_labels(client, tid, d1, "ann-a", "A", contract_labels()).json()["submitted"] is True
    detail = client.get(f"{EVAL}/tasks/{tid}").json()
    assert detail["progress"] == {
        "docs": 1, "labelled_by_A": 1, "labelled_by_B": 0, "disputed": 0, "resolved": 1,
    }  # fmt: skip
    assert detail["documents"][0]["status"] == "resolved"
    assert client.get(f"{EVAL}/tasks/{tid}/disputes").json() == []
    assert client.get(f"{EVAL}/tasks/{tid}/agreement").json() == {
        "applicable": False,
        "reason": "single_annotator",
        "docs_with_both": None,
        "fields": [],
    }

    run = client.post(f"{EVAL}/tasks/{tid}/score", json={"method_filter": "rule"}).json()
    res = run["result"]
    assert run["gold_complete"] is True and res["single_annotator"] is True
    assert "single_annotator_no_agreement" in res["warnings"]
    assert "gold_incomplete" not in res["warnings"]
    fields = res["groups"]["rule"]["fields"]
    assert fields["contract_number"]["n"] == 1 and fields["contract_number"]["tp"] == 1

    # adjudicator overrides one single label (rationale mandatory, not an annotator)
    unit = {"document_id": d1, "field_name": "customer", "line_key": ""}
    adj = {"expected_basis": expected_basis(session_factory, tid, unit),
           "annotator": "boss", "unit": unit, "flag": "value",
           "raw_value": "ТОО «Другая Компания»", "rationale": "p.1 header"}  # fmt: skip
    r = client.post(f"{EVAL}/tasks/{tid}/adjudications", json=adj)
    assert r.status_code == 201 and r.json()["role"] == "adjudicator"

    ex = client.get(f"{EVAL}/tasks/{tid}/export")
    lines = [json.loads(x) for x in ex.text.splitlines()]
    assert lines[0]["single_annotator"] is True and lines[0]["annotators_required"] == 1
    status = {x["field_name"]: x["status"] for x in lines if x["type"] == "gold"}
    assert status["customer"] == "adjudicated" and status["currency"] == "resolved_single"

    # default stays two annotators
    two = make_task(client, project_id, [d1], "contract_v1")
    assert two["annotators_required"] == 2
    assert client.get(f"{EVAL}/tasks/{two['id']}/agreement").json()["applicable"] is True
    bad = client.post(
        f"{EVAL}/tasks",
        json={"name": "x", "project_id": project_id, "document_ids": [d1],
              "schema": "contract_v1", "annotators_required": 3},
    )  # fmt: skip
    assert bad.status_code == 422


def test_annotation_migration_matches_registered_models(engine: Any) -> None:
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from qurylys.db import annotation_models  # noqa: F401  (register on Base.metadata)
    from qurylys.db.session import Base

    def include_object(
        obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any
    ) -> bool:
        if type_ == "table":
            return bool(name and name.startswith("annotation_"))
        return True

    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_object": include_object})
        assert compare_metadata(context, Base.metadata) == []


def test_adjudication_rejects_stale_and_missing_basis_without_appending(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    tid = make_task(client, project_id, [d1], "contract_v1")["id"]
    assign(client, tid, d1)
    assert post_labels(client, tid, d1, "ann-a", "A", contract_labels()).status_code == 201
    assert (
        post_labels(
            client,
            tid,
            d1,
            "ann-b",
            "B",
            contract_labels(
                {
                    "customer": {"raw_value": "ТОО «Иное»"},
                }
            ),
        ).status_code
        == 201
    )
    unit = {"document_id": d1, "field_name": "customer", "line_key": ""}
    body = {
        "annotator": "boss",
        "unit": unit,
        "flag": "value",
        "raw_value": PRINTED["customer"],
        "rationale": "synthetic header",
    }
    endpoint = f"{EVAL}/tasks/{tid}/adjudications"
    assert_problem(client.post(endpoint, json=body), 422, "validation-error")
    body["expected_basis"] = expected_basis(session_factory, tid, unit)
    # A correction after the last disputes GET changes the reviewed basis.
    assert (
        post_labels(
            client,
            tid,
            d1,
            "ann-a",
            "A",
            contract_labels(
                {
                    "customer": {"raw_value": "ТОО «Исправленное»"},
                }
            ),
        ).status_code
        == 201
    )
    assert_problem(client.post(endpoint, json=body), 409, "adjudication-basis-changed")
    assert len(client.get(f"{EVAL}/tasks/{tid}/disputes").json()) == 1
    body["expected_basis"] = expected_basis(session_factory, tid, unit)
    saved = client.post(endpoint, json=body)
    assert saved.status_code == 201, saved.text
    # Another adjudicator's append is also part of the expected basis.
    assert_problem(client.post(endpoint, json=body), 409, "adjudication-basis-changed")
    body["expected_basis"] = expected_basis(session_factory, tid, unit)
    corrected = client.post(endpoint, json={**body, "rationale": "synthetic second review"})
    assert corrected.status_code == 201, corrected.text
    assert corrected.json()["supersedes_id"] == saved.json()["id"]
    with session_factory() as db:
        count = db.scalar(
            text("SELECT count(*) FROM annotation_label WHERE task_id=:tid AND role='adjudicator'"),
            {"tid": tid},
        )
    assert count == 2


@pytest.mark.parametrize("first_role", ["A", "adjudicator"])
def test_adjudication_basis_is_checked_after_blocked_writer_commits(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    monkeypatch: pytest.MonkeyPatch,
    first_role: str,
) -> None:
    """Real overlapping transactions: pause the first writer after its locked reads.

    PostgreSQL itself must report the waiting adjudicator blocked by that writer;
    after release it must see the committed head and refuse the old basis.
    """
    import time
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from qurylys.annotation import dto, service
    from qurylys.core.errors import ApiProblem

    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    tid = make_task(client, project_id, [d1], "contract_v1")["id"]
    assign(client, tid, d1)
    assert post_labels(client, tid, d1, "ann-a", "A", contract_labels()).status_code == 201
    assert (
        post_labels(
            client,
            tid,
            d1,
            "ann-b",
            "B",
            contract_labels(
                {
                    "customer": {"raw_value": "ТОО «Иное»"},
                }
            ),
        ).status_code
        == 201
    )
    unit = {"document_id": d1, "field_name": "customer", "line_key": ""}
    adj = dto.AdjudicationCreate.model_validate(
        {
            "expected_basis": expected_basis(session_factory, tid, unit),
            "annotator": "boss",
            "unit": unit,
            "flag": "value",
            "raw_value": PRINTED["customer"],
            "rationale": "synthetic concurrent header",
        }
    )
    entered, release, waiting = Event(), Event(), Event()
    pids: dict[str, int] = {}
    original = service._new_label

    def pause_first(*args: Any, **kw: Any) -> Any:
        # Only the first transaction is allowed to reach an append with this basis.
        if args[3] == first_role:
            entered.set()
            assert release.wait(10), "test did not release the first writer"
        return original(*args, **kw)

    monkeypatch.setattr(service, "_new_label", pause_first)

    def first() -> None:
        with session_factory() as db:
            pids["first"] = db.scalar(text("SELECT pg_backend_pid()"))
            task = service.get_task(db, uuid.UUID(tid))
            if first_role == "A":
                service.save_labels(
                    db,
                    task,
                    uuid.UUID(d1),
                    dto.LabelsSubmit.model_validate(
                        {
                            "annotator": "ann-a",
                            "role": "A",
                            "submit": True,
                            "labels": [
                                {
                                    "field_name": "customer",
                                    "flag": "value",
                                    "raw_value": "ТОО «Исправленное»",
                                }
                            ],
                        }
                    ),
                )
            else:
                service.adjudicate(db, task, adj)

    def second() -> str:
        with session_factory() as db:
            pids["second"] = db.scalar(text("SELECT pg_backend_pid()"))
            task = service.get_task(db, uuid.UUID(tid))
            waiting.set()
            try:
                service.adjudicate(db, task, adj)
            except ApiProblem as exc:
                return exc.slug
            return "incorrectly-appended"

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_result = executor.submit(first)
        try:
            assert entered.wait(5), "first writer never reached locked append"
            second_result = executor.submit(second)
            assert waiting.wait(5), "second writer never started"
            blocked = False
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                with session_factory() as db:
                    blockers = db.scalar(
                        text("SELECT pg_blocking_pids(:pid)"), {"pid": pids["second"]}
                    )
                if pids["first"] in blockers:
                    blocked = True
                    break
                time.sleep(0.01)
            assert blocked, "adjudicator did not wait for the annotation writer's commit"
        finally:
            release.set()
        first_result.result(timeout=5)
        assert second_result.result(timeout=5) == "adjudication-basis-changed"
    with session_factory() as db:
        count = db.scalar(
            text("SELECT count(*) FROM annotation_label WHERE task_id=:tid AND role='adjudicator'"),
            {"tid": tid},
        )
    assert count == (1 if first_role == "adjudicator" else 0)


def test_adjudication_stale_basis_is_reported_when_correction_resolves_dispute(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    tid = make_task(client, project_id, [d1], "contract_v1")["id"]
    assign(client, tid, d1)
    assert post_labels(client, tid, d1, "ann-a", "A", contract_labels()).status_code == 201
    assert (
        post_labels(
            client,
            tid,
            d1,
            "ann-b",
            "B",
            contract_labels(
                {
                    "customer": {"raw_value": "ТОО «Иное»"},
                }
            ),
        ).status_code
        == 201
    )
    unit = {"document_id": d1, "field_name": "customer", "line_key": ""}
    body = {
        "annotator": "boss",
        "unit": unit,
        "flag": "value",
        "raw_value": PRINTED["customer"],
        "rationale": "synthetic header",
        "expected_basis": expected_basis(session_factory, tid, unit),
    }
    # B corrects its value to match A after the adjudicator read the old conflict.
    assert post_labels(client, tid, d1, "ann-b", "B", contract_labels()).status_code == 201
    assert client.get(f"{EVAL}/tasks/{tid}/disputes").json() == []
    endpoint = f"{EVAL}/tasks/{tid}/adjudications"
    assert_problem(client.post(endpoint, json=body), 409, "adjudication-basis-changed")
    body["expected_basis"] = expected_basis(session_factory, tid, unit)
    assert_problem(client.post(endpoint, json=body), 409, "unit-not-disputed")
    with session_factory() as db:
        count = db.scalar(
            text("SELECT count(*) FROM annotation_label WHERE task_id=:tid AND role='adjudicator'"),
            {"tid": tid},
        )
    assert count == 0


@pytest.mark.parametrize("change", ["value", "flag", "evidence", "comment"])
def test_submitted_assignment_refuses_changed_draft(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    change: str,
) -> None:
    """A stale tab must not replace the displayed submitted heads with a draft."""
    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    tid = make_task(client, project_id, [d1], "contract_v1", annotators_required=1)["id"]
    assert (
        client.post(
            f"{EVAL}/tasks/{tid}/assignments",
            json={"document_id": d1, "annotator": "ann-a", "role": "A"},
        ).status_code
        == 201
    )
    submitted = post_labels(client, tid, d1, "ann-a", "A", contract_labels()).json()
    url = f"{EVAL}/tasks/{tid}/documents/{d1}/form"
    params = {"annotator": "ann-a", "role": "A"}
    before = client.get(url, params=params).json()
    exported = client.get(f"{EVAL}/tasks/{tid}/export").content
    edits: dict[str, dict[str, Any]] = {
        "value": {"raw_value": "STALE-TAB"},
        "flag": {"flag": "not_present"},
        "evidence": {"evidence": {"page_no": 1, "bbox": [1, 2, 30, 40]}},
        "comment": {"comment": "stale synthetic note"},
    }
    changed = contract_labels({"contract_number": edits[change]})[:1]
    assert_problem(
        post_labels(client, tid, d1, "ann-a", "A", changed, submit=False),
        409,
        "assignment-already-submitted",
    )
    assert client.get(url, params=params).json() == before
    assert client.get(f"{EVAL}/tasks/{tid}/export").content == exported
    with session_factory() as db:
        assert db.scalar(
            text("SELECT count(*) FROM annotation_label WHERE task_id=:tid"), {"tid": tid}
        ) == len(submitted["saved"])
    # Empty and identical retries remain harmless/idempotent.
    for labels in ([], contract_labels()):
        replay = post_labels(client, tid, d1, "ann-a", "A", labels, submit=False)
        assert replay.status_code == 201
        assert replay.json() == {"saved": [], "submitted": True}
    # Deliberate final corrections remain append-only; only stale drafts are refused.
    correction = post_labels(client, tid, d1, "ann-a", "A", changed)
    assert correction.status_code == 201
    assert len(correction.json()["saved"]) == 1
    assert correction.json()["saved"][0]["supersedes_id"] == next(
        lab["id"] for lab in before["labels"] if lab["field_name"] == "contract_number"
    )
    assert correction.json()["saved"][0]["submitted"] is True


def test_boq_submitted_assignment_refuses_new_draft_row(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    boq, _ = process_boq(client, project_id, session_factory, storage, "boq_ru_grid")
    tid = make_task(client, project_id, [boq], "boq_v1")["id"]
    assign(client, tid, boq)
    labels = [
        {"field_name": field, "line_key": "p1:r1", "flag": "value", "raw_value": value}
        for field, value in {
            "row_kind": "item",
            "item_code": "1",
            "description": "Synthetic item",
            "unit": "м3",
            "quantity": "1",
            "unit_price": "10",
            "line_total": "10",
        }.items()
    ]
    assert post_labels(client, tid, boq, "ann-a", "A", labels).status_code == 201
    before = client.get(
        f"{EVAL}/tasks/{tid}/documents/{boq}/form", params={"annotator": "ann-a", "role": "A"}
    ).json()
    new_row = [{**label, "line_key": "p1:r2"} for label in labels]
    assert_problem(
        post_labels(client, tid, boq, "ann-a", "A", new_row, submit=False),
        409,
        "assignment-already-submitted",
    )
    assert (
        client.get(
            f"{EVAL}/tasks/{tid}/documents/{boq}/form", params={"annotator": "ann-a", "role": "A"}
        ).json()
        == before
    )
    # The other assignment is independent and can still save its first draft.
    other = post_labels(client, tid, boq, "ann-b", "B", new_row, submit=False)
    assert other.status_code == 201 and other.json()["submitted"] is False


def test_draft_waits_for_concurrent_submission_then_refuses(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    """Observe actual PostgreSQL blocking, then check the committed submission."""
    import time
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from qurylys.annotation import dto, service
    from qurylys.core.errors import ApiProblem

    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    tid = make_task(client, project_id, [d1], "contract_v1")["id"]
    assign(client, tid, d1)
    waiting = Event()
    pids: dict[str, int] = {}

    def stale_draft() -> str:
        with session_factory() as db:
            pids["draft"] = db.scalar(text("SELECT pg_backend_pid()"))
            task = service.get_task(db, uuid.UUID(tid))
            waiting.set()
            try:
                service.save_labels(
                    db,
                    task,
                    uuid.UUID(d1),
                    dto.LabelsSubmit.model_validate(
                        {
                            "annotator": "ann-a",
                            "role": "A",
                            "submit": False,
                            "labels": contract_labels(
                                {"contract_number": {"raw_value": "STALE-TAB"}}
                            )[:1],
                        }
                    ),
                )
            except ApiProblem as exc:
                return exc.slug
            return "incorrectly-appended"

    with session_factory() as db, ThreadPoolExecutor(max_workers=1) as executor:
        task = service.get_task(db, uuid.UUID(tid))
        first_pid = db.scalar(text("SELECT pg_backend_pid()"))
        service._lock_task_document(db, task, uuid.UUID(d1))
        result = executor.submit(stale_draft)
        try:
            assert waiting.wait(5)
            blocked = False
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                with session_factory() as probe:
                    blockers = probe.scalar(
                        text("SELECT pg_blocking_pids(:pid)"), {"pid": pids["draft"]}
                    )
                if first_pid in blockers:
                    blocked = True
                    break
                time.sleep(0.01)
            assert blocked, "draft did not wait for the submission transaction"
            service.save_labels(
                db,
                task,
                uuid.UUID(d1),
                dto.LabelsSubmit.model_validate(
                    {
                        "annotator": "ann-a",
                        "role": "A",
                        "submit": True,
                        "labels": contract_labels(),
                    }
                ),
            )
        finally:
            db.rollback()  # release on assertion failure too, before executor shutdown
        assert result.result(timeout=5) == "assignment-already-submitted"
    with session_factory() as db:
        assert (
            db.scalar(
                text("SELECT count(*) FROM annotation_label WHERE task_id=:tid"), {"tid": tid}
            )
            == 7
        )


def test_impossible_calendar_dates_cannot_become_annotation_gold(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    tid = make_task(client, project_id, [d1], "contract_v1")["id"]
    assign(client, tid, d1)
    invalid = contract_labels(
        {
            "contract_date": {"raw_value": "2025-02-31"},
            "completion_deadline": {"raw_value": "DATE:1900-02-29"},
        }
    )
    form_url = f"{EVAL}/tasks/{tid}/documents/{d1}/form"
    for submit in (False, True):
        body = assert_problem(
            post_labels(client, tid, d1, "ann-a", "A", invalid, submit=submit),
            422,
            "invalid-label",
        )
        assert {e["field_name"]: e["code"] for e in body["errors"]} == {
            "contract_date": "invalid-date",
            "completion_deadline": "invalid-deadline",
        }
        form = client.get(form_url, params={"annotator": "ann-a", "role": "A"}).json()
        assert form["labels"] == [] and form["submitted"] is False

    # A genuine leap day is accepted; create actual disputes in both date fields.
    valid = contract_labels(
        {
            "contract_date": {"raw_value": "2024-02-29"},
            "completion_deadline": {"raw_value": "DATE:2000-02-29"},
        }
    )
    assert post_labels(client, tid, d1, "ann-a", "A", valid).status_code == 201
    assert post_labels(client, tid, d1, "ann-b", "B", contract_labels()).status_code == 201
    with session_factory() as db:
        before = db.scalar(
            text("SELECT count(*) FROM annotation_label WHERE task_id = :t"), {"t": tid}
        )
    for field, raw, code in (
        ("contract_date", "2025-02-29", "invalid-date"),
        ("completion_deadline", "DATE:2025-13-01", "invalid-deadline"),
    ):
        unit = {"document_id": d1, "field_name": field}
        request = {
            "annotator": "synthetic adjudicator",
            "unit": unit,
            "flag": "value",
            "raw_value": raw,
            "rationale": "Synthetic calendar regression",
            "expected_basis": expected_basis(session_factory, tid, unit),
        }
        body = assert_problem(
            client.post(f"{EVAL}/tasks/{tid}/adjudications", json=request), 422, "invalid-label"
        )
        assert body["errors"][0]["code"] == code
    with session_factory() as db:
        after = db.scalar(
            text("SELECT count(*) FROM annotation_label WHERE task_id = :t"), {"t": tid}
        )
    assert after == before == 14
    disputes = client.get(f"{EVAL}/tasks/{tid}/disputes").json()
    assert {d["unit"]["field_name"] for d in disputes} == {"contract_date", "completion_deadline"}
