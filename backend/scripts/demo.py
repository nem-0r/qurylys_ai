"""Reproducible SYNTHETIC product smoke, optionally with an offline empty-model pilot.

Run from backend/: uv run python scripts/demo.py [--research]
Never starts services, configures/downloads models, freezes research or deletes history.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import uuid
from collections.abc import Callable, Sequence
from contextlib import suppress
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from qurylys.core.config import get_settings

ROOT = Path(__file__).resolve().parents[2]
PDFS = ROOT / "datasets" / "synthetic"
PILOT = ROOT / "backend" / "tests" / "fixtures" / "research" / "synthetic_pilot_v1"
ARTIFACTS = ROOT / "var" / "synthetic_demo"
TERMINAL = {"COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED", "DEAD"}


class DemoError(Exception):
    """Public failure reason; never contains response bodies or credential values."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise DemoError(message)


def api_base(raw: str) -> str:
    try:
        url = urlsplit(raw)
        valid = (
            url.scheme == "http"
            and url.hostname in {"127.0.0.1", "localhost", "::1"}
            and url.port in {8001, 3100}
            and url.username is None
            and url.password is None
            and not url.query
            and not url.fragment
            and url.path in {"", "/", "/api/v1", "/api/v1/"}
        )
    except ValueError:
        valid = False
    require(valid, "API URL must be loopback HTTP on port 8001 or 3100, without credentials/query")
    return f"{url.scheme}://{url.netloc}/api/v1"


def new_artifacts(parent: Path = ARTIFACTS) -> tuple[str, Path]:
    namespace = (
        "SYNTHETIC-DEMO-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:12]
    )
    parent.mkdir(parents=True, exist_ok=True)
    directory = parent / namespace
    directory.mkdir(exist_ok=False)
    write_new(
        directory / "SYNTHETIC_DEMO.json",
        {
            "namespace": namespace,
            "synthetic": True,
            "research_quality_claim": False,
            "automatic_cleanup": False,
        },
    )
    return namespace, directory


def write_new(path: Path, data: Any) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, default=str)
        stream.write("\n")


class Api:
    def __init__(self, client: httpx.Client) -> None:
        self.client = client

    def json(
        self, method: str, path: str, *, statuses: tuple[int, ...] = (200,), **kwargs: Any
    ) -> Any:
        try:
            response = self.client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise DemoError("Local API transport failed; check the configured stack") from exc
        require(
            response.status_code in statuses,
            f"API step {method} {path} returned HTTP {response.status_code}",
        )
        try:
            return response.json()
        except ValueError as exc:
            raise DemoError("Local API returned a non-JSON response") from exc


def wait_job(
    api: Api,
    job_id: str,
    *,
    timeout: float,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    deadline = clock() + timeout
    while clock() < deadline:
        job: dict[str, Any] = api.json("GET", f"/jobs/{job_id}")
        if job["status"] in TERMINAL:
            require(
                job["status"] == "COMPLETED", "Synthetic processing did not complete successfully"
            )
            return job
        sleep(min(0.5, max(0, deadline - clock())))
    raise DemoError(
        "Synthetic processing timed out; check worker/queues without restarting this demo"
    )


def _field_values(fields: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {field["field_name"]: field for field in fields}


def product_demo(
    api: Api,
    namespace: str,
    *,
    timeout: float = 120,
    on_project: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    project = api.json(
        "POST",
        "/projects",
        statuses=(201,),
        json={
            "name": namespace,
            "description": "SYNTHETIC demo only; no real/private documents",
            "allow_hosted_llm": False,
        },
    )
    pid = project["id"]
    if on_project is not None:
        on_project(pid)
    documents: dict[str, str] = {}
    jobs = []
    for filename, kind in (("contract_ru_boq.pdf", "contract"), ("boq_ru_grid.pdf", "boq")):
        with (PDFS / filename).open("rb") as stream:
            upload = api.json(
                "POST",
                f"/projects/{pid}/documents",
                statuses=(202,),
                headers={"Idempotency-Key": str(uuid.uuid4())},
                data={"doc_type": kind},
                files={"file": (filename, stream, "application/pdf")},
            )
        documents[kind] = upload["document_id"]
        job = wait_job(api, upload["job_id"], timeout=timeout)
        jobs.append({"id": job["id"], "status": job["status"], "stages": job.get("stages", [])})
    contract = documents["contract"]
    fields = _field_values(api.json("GET", f"/documents/{contract}/fields")["fields"])
    expected = json.loads((PDFS / "contract_ru_boq.json").read_text())["expected"]
    for name, value in expected.items():
        require(name in fields, f"Expected synthetic field missing: {name}")
        current = fields[name]["current_value"]
        if isinstance(value, dict):
            require(json.loads(current) == value, f"Synthetic structured field mismatch: {name}")
        elif name == "total_amount":
            require(Decimal(current) == Decimal(value), "Synthetic amount mismatch")
        else:
            require(current == value, f"Synthetic field mismatch: {name}")
        require(
            fields[name]["method"] == "rule", "Demo unexpectedly used a non-rule extraction method"
        )
    amount = fields["total_amount"]
    require(
        amount["evidence_status"] == "located" and bool(amount["evidence"]),
        "Synthetic amount has no located evidence",
    )
    evidence = amount["evidence"][0]
    x0, y0, x1, y1 = evidence["bbox"]
    require(
        0 <= x0 < x1 <= evidence["page_width"] and 0 <= y0 < y1 <= evidence["page_height"],
        "Synthetic source bbox is invalid",
    )
    rows = api.json("GET", f"/documents/{documents['boq']}/boq-lines")["lines"]
    expected_rows = json.loads((PDFS / "boq_ru_grid.json").read_text())["expected_items"]
    items = {row["item_code"]: row for row in rows if row["row_kind"] == "item"}
    require(len(items) == len(expected_rows), "Synthetic BoQ item count mismatch")
    for row in expected_rows:
        actual = items[row["item_code"]]
        for key in ("quantity", "unit_price", "line_total"):
            require(Decimal(actual[key]) == Decimal(row[key]), f"Synthetic BoQ mismatch: {key}")
    initial = api.json("POST", f"/projects/{pid}/validate", statuses=(201,))
    findings = api.json("GET", f"/projects/{pid}/findings")
    comparison = [
        item for item in findings["items"] if item["rule_id"] == "compare.contract_boq_total.v1"
    ]
    require(
        bool(comparison) and all(item["severity"] == "info" for item in comparison),
        "Synthetic initial totals are unexpectedly inconsistent",
    )
    review_path = f"/documents/{contract}/fields/{amount['id']}/reviews"
    approved = api.json(
        "POST",
        review_path,
        statuses=(201,),
        json={
            "action": "approve",
            "expected_seq": amount["review_seq"],
            "comment": "SYNTHETIC demo approval",
        },
    )
    correction = api.json(
        "POST",
        review_path,
        statuses=(201,),
        json={
            "action": "correct",
            "value": "1120001.00",
            "reason_code": "other",
            "expected_seq": approved["seq"],
            "comment": "SYNTHETIC intentional mismatch to demonstrate automatic validation",
        },
    )
    revalidation = correction.get("revalidation") or {}
    require(
        revalidation.get("status") == "completed" and revalidation.get("run_id") != initial["id"],
        "Correction was saved but automatic validation was not confirmed complete",
    )
    changed = _field_values(api.json("GET", f"/documents/{contract}/fields")["fields"])[
        "total_amount"
    ]
    require(
        Decimal(changed["current_value"]) == Decimal("1120001"),
        "Correction not reflected in current field",
    )
    require(
        changed["validation_status"] == "warning", "Corrected mismatch did not update field status"
    )
    latest = api.json("GET", f"/projects/{pid}/findings")
    require(
        latest["run"]["id"] == revalidation["run_id"],
        "Automatic validation is not the latest result",
    )
    restored = api.json(
        "POST",
        review_path,
        statuses=(201,),
        json={
            "action": "correct",
            "value": "1120000.00",
            "reason_code": "other",
            "expected_seq": correction["seq"],
            "comment": "SYNTHETIC restore fixture value; prior decisions remain immutable",
        },
    )
    require(
        (restored.get("revalidation") or {}).get("status") == "completed",
        "Restored amount was not revalidated",
    )
    final = _field_values(api.json("GET", f"/documents/{contract}/fields")["fields"])[
        "total_amount"
    ]
    require(
        Decimal(final["current_value"]) == Decimal("1120000")
        and final["validation_status"] == "ok",
        "Restored fixture total is not consistent",
    )
    require(
        final["review_seq"] == approved["seq"] + 2, "Review history sequence was not append-only"
    )
    return {
        "project_id": pid,
        "documents": documents,
        "jobs": jobs,
        "checks": {
            "expected_contract_fields": len(expected),
            "boq_items": len(items),
            "located_bbox": True,
            "approval": True,
            "correction_auto_validation": True,
            "restored_status": final["validation_status"],
            "append_only_review_seq": final["review_seq"],
        },
        "validation_runs": [
            initial["id"],
            revalidation["run_id"],
            restored["revalidation"]["run_id"],
        ],
    }


def research_demo(sf: sessionmaker[Session], namespace: str, directory: Path) -> dict[str, Any]:
    # These imports and all research/DB work happen only on the explicit --research branch.
    from qurylys.db.research_models import ExperimentConfig, FieldScore, ModelCall, ResearchDataset
    from qurylys.research.analysis import run_analysis
    from qurylys.research.dataset import import_dataset, validate_dataset
    from qurylys.research.experiments import create_config, create_run, run_progress
    from qurylys.research.invocation import DEFAULT_RETRY
    from qurylys.research.ledger import DbLedgerWriter
    from qurylys.research.prompts import build_output_schema, build_template, validate_output
    from qurylys.research.providers import build_provider_factory
    from qurylys.research.runner import execute_run
    from qurylys.research.scoring_stage import score_run

    target = directory / "research-input"
    shutil.copytree(PILOT, target)
    manifest_file = target / "manifest.json"
    manifest = json.loads(manifest_file.read_text())
    require(
        len(manifest["samples"]) == 5
        and all(sample["origin"] == "synthetic" for sample in manifest["samples"]),
        "Research fixture is not the expected five synthetic samples",
    )
    manifest["name"] = namespace
    manifest["hosted_use_permitted"] = False
    if manifest.get("glossary"):
        manifest["glossary"]["name"] = namespace + "-glossary"
    manifest_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    with sf.begin() as session:
        dataset = import_dataset(session, target)
        require(
            validate_dataset(session, dataset.id).ok, "Copied synthetic research dataset is invalid"
        )
        config = create_config(
            session,
            name=namespace,
            prompt_version="synthetic-empty-demo-v1",
            provider="mock",
            model_id="offline-empty-demo",
            is_hosted=False,
            hosted_opt_in=False,
            prompt_template_text=build_template(),
            output_schema=build_output_schema(),
            params={
                "temperature": 0.0,
                "top_p": 1.0,
                "max_output_tokens": 256,
                "retry": dict(DEFAULT_RETRY),
            },
            repetitions=3,
            bootstrap_resamples=100,
        )
        run = create_run(session, config.id, dataset.id, "pilot")
        require(run.planned_calls == 90, "Synthetic pilot plan is not 90 calls")
        dataset_id, config_id, run_id = dataset.id, config.id, run.id
    ledger = DbLedgerWriter(sf)
    # Existing DefaultMock returns {} / {lines: []}; it never reads the gold labels.
    factory = build_provider_factory(config, "mock", get_settings(), ledger, confirmed_hosted=False)
    summary = execute_run(
        sf, run_id, provider_factory=factory, ledger=ledger, output_validator=validate_output
    )
    require(
        summary.status == "completed" and summary.executed == 90,
        "Offline synthetic pilot did not finish all 90 calls",
    )
    score_run(sf, run_id)
    outcome = run_analysis(
        sf, run_id, out_dir=directory / "research-export", bootstrap_resamples=100, pilot=True
    )
    require(
        outcome.is_pilot and outcome.manifest["label"] == "PILOT - not confirmatory",
        "Research output lost its non-confirmatory pilot label",
    )
    with sf() as session:
        correct = session.scalar(
            select(func.count())
            .select_from(FieldScore)
            .join(ModelCall, ModelCall.id == FieldScore.model_call_id)
            .where(ModelCall.experiment_run_id == run_id, FieldScore.is_correct.is_(True))
        )
        require(
            correct == 0,
            "Empty mock predictions unexpectedly scored correct; inspect the fixture/scoring",
        )
        progress = run_progress(session, run_id)
        require(progress["cost_usd"] == "0", "Offline mock pilot unexpectedly recorded model spend")
        stored_config = session.get(ExperimentConfig, config_id)
        stored_dataset = session.get(ResearchDataset, dataset_id)
        require(
            stored_config is not None
            and stored_config.status == "draft"
            and stored_dataset is not None
            and stored_dataset.frozen_at is None,
            "Demo must never freeze research",
        )
    return {
        "dataset_id": str(dataset_id),
        "config_id": str(config_id),
        "run_id": str(run_id),
        "analysis_run_ids": [str(value) for value in outcome.analysis_run_ids],
        "planned_calls": 90,
        "terminal_calls": progress["by_status"]["terminal"],
        "prediction_source": "offline empty mock; no gold-copy predictions",
        "correct_units": correct,
        "cost_usd": "0",
        "is_pilot": True,
        "confirmatory": False,
        "exports": str(outcome.out_dir),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default="http://127.0.0.1:8001")
    parser.add_argument(
        "--research",
        action="store_true",
        help="Also run the offline 90-call EMPTY-prediction pilot",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=120,
        help="Per-document processing timeout, seconds (1-600)",
    )
    args = parser.parse_args(argv)
    directory: Path | None = None
    try:
        base = api_base(args.api_url)
        require(1 <= args.timeout <= 600, "Timeout must be between 1 and 600 seconds")
        settings = get_settings()
        token = settings.api_token.get_secret_value() if settings.api_token else None
        namespace, directory = new_artifacts()
        result: dict[str, Any] = {
            "namespace": namespace,
            "synthetic": True,
            "artifacts": str(directory),
            "complete": False,
        }
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with httpx.Client(
            base_url=base + "/",
            headers=headers,
            timeout=30,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            result["product"] = product_demo(
                Api(client),
                namespace,
                timeout=args.timeout,
                on_project=lambda project_id: write_new(
                    directory / "product-created.json",
                    {"project_id": project_id, "namespace": namespace},
                ),
            )
        if args.research:
            # Same local configured DB as the API; refuse an accidentally remote DB target.
            database = make_url(settings.database_url)
            require(
                database.host in {"127.0.0.1", "localhost", "::1"},
                "Research demo requires a loopback database",
            )
            from qurylys.db.models import Project
            from qurylys.db.session import SessionLocal

            with SessionLocal() as session:
                project = session.get(Project, uuid.UUID(result["product"]["project_id"]))
                require(
                    project is not None and project.name == namespace,
                    "Configured research DB does not match the API project",
                )
            result["research"] = research_demo(SessionLocal, namespace, directory)
        else:
            result["research"] = {
                "executed": False,
                "reason": "Use --research for the separate offline pilot",
            }
        result["complete"] = True
        write_new(directory / "result.json", result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (DemoError, OSError, ValueError) as exc:
        # DemoError strings are authored above; external exception strings may contain secrets.
        reason = (
            str(exc) if isinstance(exc, DemoError) else "Demo filesystem/configuration step failed"
        )
    except Exception:
        reason = "Demo dependency/service operation failed; inspect local service diagnostics"
    failure = {
        "complete": False,
        "error": reason,
        "artifacts": str(directory) if directory else None,
        "cleanup_performed": False,
        "note": "A partial synthetic project/run may remain; existing data was not deleted",
    }
    if directory:
        with suppress(OSError, ValueError):
            write_new(directory / "failure.json", failure)
    print(json.dumps(failure, ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
