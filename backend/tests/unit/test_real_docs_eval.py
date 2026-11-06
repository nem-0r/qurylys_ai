"""No network/model; privacy and accounting regression tests for the API collector."""

import importlib.util
import json
import unittest
from pathlib import Path

import httpx

SCRIPT = Path(__file__).resolve().parents[3] / "backend/scripts/real_docs_eval.py"
spec = importlib.util.spec_from_file_location("real_docs_eval", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
P = "10000000-0000-4000-8000-000000000001"
D = "20000000-0000-4000-8000-000000000001"
J = "30000000-0000-4000-8000-000000000001"
R = "40000000-0000-4000-8000-000000000001"
SECRET = "PRIVATE_PERSON_123456789012"


class TestMetrics(unittest.TestCase):
    def test_empty_field_and_item_codes_do_not_expose_values(self):
        self.setup_data()
        self.routes[f"/documents/{D}/fields"]["fields"][0]["current_value"] = "  "
        self.routes[f"/documents/{D}/boq-lines"]["lines"][0]["item_code"] = SECRET
        result = self.run_collect()
        row = result["documents"][0]
        self.assertFalse(row["fields"]["customer"]["found"])
        self.assertEqual(row["boq_items_with_item_code"], 1)
        self.assertEqual(row["boq_row_kinds"], {"item": 1})
        self.assertNotIn(SECRET, json.dumps(result))

    def setup_data(self, status="COMPLETED"):
        self.manifest = [
            {
                "id": "rd001",
                "doc_type_guess": "contract",
                "language_guess": "mixed",
                "format": "pdf",
                "pages": 2,
            }
        ]
        self.state = {"project_id": P, "documents": {"rd001": {"document_id": D, "job_id": J}}}
        self.routes = {
            f"/projects/{P}": {"id": P, "allow_hosted_llm": False, "name": SECRET},
            f"/documents/{D}": {
                "id": D,
                "project_id": P,
                "filename_original": SECRET,
                "language": "mixed",
                "doc_type": "contract",
                "page_count": 2,
                "index_status": "not_indexed",
            },
            f"/jobs/{J}": {
                "document_id": D,
                "status": status,
                "created_at": "2026-11-06T01:00:00Z",
                "finished_at": "2026-11-06T01:00:05.5Z" if status == "COMPLETED" else None,
                "error": {"message": SECRET} if status == "FAILED" else None,
                "stages": [{"stage": "extract", "status": "succeeded", "duration_ms": 2}],
            },
            f"/documents/{D}/pages": [
                {"is_probably_scanned": True, "has_text_layer": False},
                {"is_probably_scanned": False, "has_text_layer": True},
            ],
            f"/documents/{D}/fields": {
                "extraction_run_id": R,
                "fields": [
                    {
                        "field_name": "customer",
                        "current_value": SECRET,
                        "raw_value": SECRET,
                        "evidence_status": "located",
                        "evidence": [{"text_span": SECRET, "source": "ocr"}],
                        "method": "rule",
                    },
                    {
                        "field_name": "contract_number",
                        "current_value": None,
                        "evidence_status": "not_found",
                    },
                    {"field_name": SECRET, "current_value": SECRET},
                ],
            },
            f"/documents/{D}/boq-lines": {
                "lines": [
                    {
                        "description": SECRET,
                        "row_kind": "item",
                        "row_bbox": [0, 1, 2, 3],
                        "quantity": "3",
                        "unit_price": "4",
                        "line_total": "12",
                    }
                ]
            },
            f"/projects/{P}/findings": {"items": [], "run": None, "next_cursor": None},
        }
        self.requests = []

    def request(self, request):
        self.requests.append(request)
        self.assertEqual(request.method, "GET")
        self.assertEqual(request.url.host, "127.0.0.1")
        self.assertEqual(request.url.port, 8001)
        key = request.url.path.removeprefix("/api/v1")
        body = self.routes[key]
        return body if isinstance(body, httpx.Response) else httpx.Response(200, json=body)

    def run_collect(self):
        with httpx.Client(transport=httpx.MockTransport(self.request)) as client:
            return m.collect(client, self.manifest, self.state, P)

    def test_presence_elapsed_and_privacy(self):
        self.setup_data()
        result = self.run_collect()
        encoded = json.dumps(result)
        self.assertNotIn(SECRET, encoded)
        row = result["documents"][0]
        self.assertTrue(row["fields"]["customer"]["found"])
        self.assertFalse(row["fields"]["contract_number"]["found"])
        self.assertEqual(row["fields"]["customer"]["ocr_evidence_count"], 1)
        self.assertIn("contract_date", row["field_rows_missing"])
        self.assertEqual(row["scanned_pages"], 1)
        self.assertEqual(row["queue_inclusive_elapsed_s"], 5.5)
        self.assertEqual(
            result["aggregates"]["all"]["field_presence"]["contract_date"], {"row_missing": 1}
        )

    def test_pending_and_failed_jobs_are_not_completions(self):
        for status in ("QUEUED", "FAILED"):
            with self.subTest(status=status):
                self.setup_data(status)
                result = self.run_collect()
                self.assertEqual(result["documents"][0]["job_status"], status)
                self.assertIsNone(result["aggregates"]["all"]["queue_inclusive_elapsed_median_s"])
                self.assertNotIn(SECRET, json.dumps(result))

    def test_missing_api_and_redirects_never_become_zero_rows(self):
        self.setup_data()
        self.routes[f"/documents/{D}/boq-lines"] = httpx.Response(
            302, headers={"Location": "https://example.com/"}
        )
        self.routes[f"/documents/{D}/fields"] = httpx.Response(500, text=SECRET)
        result = self.run_collect()
        row = result["documents"][0]
        self.assertNotIn("boq_line_count", row)
        self.assertNotIn("fields", row)
        self.assertEqual(row["collection_status"], "partial_api_error")
        self.assertEqual(len(result["api_errors"]), 2)
        self.assertNotIn(SECRET, json.dumps(result))

    def test_unuploaded_file_stays_explicit(self):
        self.setup_data()
        self.state["documents"] = {}
        result = self.run_collect()
        self.assertEqual(result["documents"][0]["collection_status"], "not_uploaded")
        self.assertNotIn("boq_line_count", result["documents"][0])
        self.assertEqual(len(self.requests), 2)

    def test_findings_cursor_pins_run_and_avoids_personal_data(self):
        self.setup_data()
        original = self.request

        def respond(request):
            if request.url.path.endswith("/findings"):
                if request.url.params.get("cursor"):
                    self.assertEqual(request.url.params["run_id"], R)
                    return httpx.Response(
                        200,
                        json={
                            "run": {"id": R, "status": "completed"},
                            "items": [
                                {
                                    "rule_id": "compare.contract_boq_total.v1",
                                    "document_id": None,
                                    "explanation": SECRET,
                                }
                            ],
                            "next_cursor": None,
                        },
                    )
                return httpx.Response(
                    200,
                    json={
                        "run": {"id": R, "status": "completed"},
                        "items": [
                            {
                                "rule_id": "boq.no_lines.v1",
                                "document_id": D,
                                "details": {"sensitive": SECRET},
                            }
                        ],
                        "next_cursor": "next",
                    },
                )
            return original(request)

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            result = m.collect(client, self.manifest, self.state, P)
        self.assertEqual(result["validation"]["total_observed"], 2)
        self.assertTrue(result["validation"]["complete"])
        self.assertEqual(result["documents"][0]["validation_by_rule"], {"boq.no_lines.v1": 1})
        self.assertEqual(
            result["validation"]["project_level_by_rule"], {"compare.contract_boq_total.v1": 1}
        )
        self.assertNotIn(SECRET, json.dumps(result))

    def test_project_hosted_and_cross_project_checks(self):
        self.setup_data()
        self.routes[f"/projects/{P}"]["allow_hosted_llm"] = True
        with self.assertRaises(ValueError):
            self.run_collect()
        self.setup_data()
        self.routes[f"/documents/{D}"]["project_id"] = J
        with self.assertRaises(ValueError):
            self.run_collect()

    def test_cursor_cycle_marks_partial(self):
        self.setup_data()
        self.routes[f"/projects/{P}/findings"] = {
            "run": {"id": R, "status": "completed"},
            "items": [],
            "next_cursor": "same",
        }
        result = self.run_collect()
        self.assertFalse(result["validation"]["complete"])
        self.assertEqual(result["api_errors"][-1]["failure"], "cursor_cycle")

    def test_partial_completion_and_failed_tables_are_preserved(self):
        self.setup_data("PARTIALLY_COMPLETED")
        self.routes[f"/jobs/{J}"]["stages"] = [
            {"stage": "text", "status": "succeeded", "duration_ms": 3},
            {"stage": "tables", "status": "failed", "duration_ms": 4, "error_code": "stage_failed"},
        ]
        result = self.run_collect()
        self.assertEqual(result["documents"][0]["job_status"], "PARTIALLY_COMPLETED")
        self.assertEqual(result["aggregates"]["all"]["job_status"], {"PARTIALLY_COMPLETED": 1})
        self.assertEqual(result["aggregates"]["all"]["failed_stages"], {"tables": 1})

    def test_missing_field_row_is_not_counted_as_not_found(self):
        self.setup_data()
        self.routes[f"/documents/{D}/fields"]["fields"] = []
        result = self.run_collect()
        self.assertEqual(result["documents"][0]["fields"], {})
        presence = result["aggregates"]["all"]["field_presence"]["customer"]
        self.assertEqual(presence, {"row_missing": 1})
        self.assertNotIn("not_found", presence)

    def test_null_and_zero_are_distinct_presence_values(self):
        self.setup_data()
        self.routes[f"/documents/{D}/fields"]["fields"] = [
            {"field_name": "total_amount", "current_value": "0.00", "method": "rule"},
            {"field_name": "customer", "current_value": None, "evidence_status": "not_applicable"},
        ]
        result = self.run_collect()
        fields = result["documents"][0]["fields"]
        self.assertTrue(fields["total_amount"]["found"])
        self.assertFalse(fields["customer"]["found"])
        self.assertEqual(fields["customer"]["evidence_status"], "not_applicable")


if __name__ == "__main__":
    unittest.main()
