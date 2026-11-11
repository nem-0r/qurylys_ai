"""Score language breakdowns on processed synthetic contracts (kk / ru / mixed)."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pymupdf
import pytest
from conftest import BACKEND
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from test_annotation_api import (
    EVAL,
    assign,
    make_task,
    post_labels,
    process_contract,
)
from test_api_projects_documents import upload

from qurylys.annotation import scoring, service
from qurylys.db.models import Document, ExtractedField, ExtractionRun
from qurylys.evaluation.models import CONTRACT_FIELDS
from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner
from qurylys.jobs.service import Outcome, run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration

NAMES = ("contract_kk", "contract_ru", "contract_mixed")


def system_labels(
    sf: sessionmaker[Session], doc_id: str, no_evidence: tuple[str, ...] = ()
) -> list[dict[str, Any]]:
    """Annotator labels copied from what the system printed (gold == prediction where found)."""
    with sf() as s:
        run = s.scalars(
            select(ExtractionRun).where(ExtractionRun.document_id == uuid.UUID(doc_id))
        ).one()
        rows = {
            f.field_name: f.raw_value
            for f in s.scalars(
                select(ExtractedField).where(ExtractedField.extraction_run_id == run.id)
            )
        }
    out: list[dict[str, Any]] = []
    for name in CONTRACT_FIELDS:
        raw = rows.get(name)
        item: dict[str, Any] = {"field_name": name}
        if raw:
            item.update(flag="value", raw_value=raw)
        else:
            item.update(flag="not_present")
        if name not in no_evidence:
            item["evidence"] = {"page_no": 1}
        out.append(item)
    return out


def counts_sum(buckets: dict[str, Any], field: str, key: str) -> int:
    return sum(b["fields"][field][key] for b in buckets.values() if field in b["fields"])


def test_language_breakdown_buckets_and_totals(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    ids = {n: process_contract(client, project_id, session_factory, storage, n) for n in NAMES}
    with session_factory() as s:
        langs = {n: s.get(Document, uuid.UUID(i)).language for n, i in ids.items()}  # type: ignore[union-attr]
    assert langs["contract_kk"] == "kk" and langs["contract_ru"] == "ru"
    assert langs["contract_mixed"] in ("mixed", "kk", "ru")

    tid = make_task(client, project_id, list(ids.values()), "contract_v1")["id"]
    no_ev = ("contractor", "currency")
    for did in ids.values():
        assign(client, tid, did)
        labels = system_labels(session_factory, did, no_ev)
        assert post_labels(client, tid, did, "ann-a", "A", labels).status_code == 201
        assert post_labels(client, tid, did, "ann-b", "B", labels).status_code == 201

    detail = client.get(f"{EVAL}/tasks/{tid}").json()
    assert {d["document_id"]: d["language"] for d in detail["documents"]} == {
        ids[n]: langs[n] for n in NAMES
    }

    run = client.post(f"{EVAL}/tasks/{tid}/score", json={}).json()
    res = run["result"]
    assert res["gold_complete"] is True and "evidence_page_text_unavailable" not in res["warnings"]

    # document-language buckets: one document per language present
    by_doc = res["by_document_language"]["rule"]
    assert set(by_doc) == set(langs.values())
    assert sum(b["docs"] for b in by_doc.values()) == res["docs_scored"] == 3
    assert by_doc["kk"]["docs"] >= 1 and by_doc["ru"]["docs"] >= 1

    # evidence-page buckets: page 1 of each document classified from its own text;
    # fields without evidence fall into und
    info = res["evidence_language"]
    assert (
        info["rule"]["version"] == "page-lang-v1"
        and info["rule"]["kk_letter_share_threshold"] == 0.015
    )
    assert info["unavailable_documents"] == 0
    assert info["units"]["und"] == len(no_ev) * 3
    assert sum(info["units"].values()) == len(CONTRACT_FIELDS) * 3
    by_ev = res["by_evidence_language"]["rule"]
    assert "und" in by_ev and "kk" in by_ev and "ru" in by_ev
    assert by_ev["kk"]["docs"] >= 1 and by_ev["ru"]["docs"] >= 1
    for f in no_ev:
        assert by_ev["und"]["fields"][f]["n"] == 3

    # totals of every grouping equal the ungrouped result
    total = res["groups"]["rule"]["fields"]
    for grouped in (by_doc, by_ev):
        for field, m in total.items():
            for key in ("n", "tp", "fp", "fn", "tn", "disputed", "pending", "excluded_ambiguous"):
                assert counts_sum(grouped, field, key) == m[key], (field, key)

    # ... and equal a fresh computation without any language machinery
    with session_factory() as s:
        task = service.get_task(s, uuid.UUID(tid))
        plain = scoring.compute(s, service.load_state(s, task), None, None)
    assert plain.result.model_dump(mode="json", by_alias=True)["groups"] == res["groups"]
    # without page text every evidence unit is und, document buckets are unchanged
    assert plain.result.evidence_language is not None
    assert plain.result.evidence_language.units["ru"] == 0
    assert plain.result.evidence_language.units["kk"] == 0
    assert "evidence_page_text_unavailable" in plain.result.warnings
    assert (
        plain.result.model_dump(mode="json")["by_document_language"] == res["by_document_language"]
    )

    # stored run round-trips; export meta carries the breakdown
    stored = client.get(f"{EVAL}/tasks/{tid}/scores").json()[0]["result"]
    assert stored["by_evidence_language"] == res["by_evidence_language"]
    export = client.get(f"{EVAL}/tasks/{tid}/export").text.splitlines()
    meta = json.loads(export[0])
    lb = meta["language_breakdown"]
    assert lb["evidence_page_rule"]["version"] == "page-lang-v1"
    assert lb["evidence_units"] == info["units"]
    assert set(lb["by_document_language"]["rule"]) == set(by_doc)


def test_evidence_language_degrades_to_und_when_text_unreadable(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    d1 = process_contract(client, project_id, session_factory, storage, "contract_ru")
    tid = make_task(client, project_id, [d1], "contract_v1")["id"]
    assign(client, tid, d1)
    labels = system_labels(session_factory, d1)
    post_labels(client, tid, d1, "ann-a", "A", labels)
    post_labels(client, tid, d1, "ann-b", "B", labels)

    def boom(doc: Document, ocr: bool) -> dict[int, str]:
        raise OSError("gone")

    with session_factory() as s:
        task = service.get_task(s, uuid.UUID(tid))
        comp = scoring.compute(s, service.load_state(s, task), None, boom)
    ev = comp.result.evidence_language
    assert ev is not None and ev.unavailable_documents == 1
    assert ev.units == {"ru": 0, "kk": 0, "und": len(CONTRACT_FIELDS)}
    assert "evidence_page_text_unavailable" in comp.result.warnings
    assert set(comp.result.by_evidence_language["rule"]) == {"und"}


def test_bilingual_two_page_contract_buckets_by_evidence_page(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    """One RU page + one KK page: Document.language == mixed; evidence on p1 -> ru, p2 -> kk."""
    syn = BACKEND.parent / "datasets" / "synthetic"
    out = pymupdf.open()  # type: ignore[no-untyped-call]
    for name in ("contract_ru", "contract_kk"):
        with pymupdf.open(syn / f"{name}.pdf") as src:  # type: ignore[no-untyped-call]
            out.insert_pdf(src)
    r = upload(client, project_id, out.tobytes(), "bilingual.pdf", form={"doc_type": "contract"})
    assert r.status_code == 202, r.text
    outcome = run_job(
        uuid.UUID(r.json()["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=PymupdfPipelineRunner(),
    )
    assert outcome is Outcome.COMPLETED
    did = r.json()["document_id"]
    with session_factory() as s:
        assert s.get(Document, uuid.UUID(did)).language == "mixed"  # type: ignore[union-attr]

    tid = make_task(client, project_id, [did], "contract_v1")["id"]
    assign(client, tid, did)
    labels = system_labels(session_factory, did)
    for i, item in enumerate(labels):
        item["evidence"] = {"page_no": 1 if i < 4 else 2}
    post_labels(client, tid, did, "ann-a", "A", labels)
    post_labels(client, tid, did, "ann-b", "B", labels)

    res = client.post(f"{EVAL}/tasks/{tid}/score", json={}).json()["result"]
    assert set(res["by_document_language"]["rule"]) == {"mixed"}
    assert res["evidence_language"]["units"] == {"ru": 4, "kk": 3, "und": 0}
    by_ev = res["by_evidence_language"]["rule"]
    assert set(by_ev) == {"ru", "kk"}
    assert all(m["n"] == 1 for m in by_ev["ru"]["fields"].values())
    assert list(by_ev["ru"]["fields"]) == list(CONTRACT_FIELDS[:4])
