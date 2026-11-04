import { API_URL } from "./live-transport";
/** Explicit synthetic-only pagination smoke against the ordinary API/worker. */
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { expect, it } from "vitest";
import { api, USE_MOCKS } from "../src/lib/api/client";

it("reads all append-only field decisions beyond both the inline and HTTP page limits", async () => {
  expect(USE_MOCKS).toBe(false); expect(API_URL).toBe("http://localhost:8001");
  const project = await api.createProject({ name: "Field history web smoke (synthetic)", description: "Synthetic paginated review history; no hosted calls", allow_hosted_llm: false });
  const bytes = await readFile(new URL("../public/demo-contract.pdf", import.meta.url));
  const uploaded = await api.upload(project.id, new File([bytes], "synthetic-field-history.pdf", { type: "application/pdf" }), "contract");
  const evidence: Record<string, unknown> = { project_id: project.id, document_id: uploaded.document_id, job_id: uploaded.job_id, note: "Real HTTP on 8001, ordinary worker, repository synthetic PDF only. No inline runner, explicit model requests, external services or backend edits. Transport/output check, not browser QA." };
  const directory = new URL("../.smoke/", import.meta.url); await mkdir(directory, { recursive: true });
  const save = () => writeFile(new URL("field-history-api-smoke.json", directory), JSON.stringify(evidence, null, 2)); await save();
  let job = await api.job(uploaded.job_id); const deadline = Date.now() + 30_000;
  while (["PENDING", "QUEUED", "PROCESSING", "RETRYING"].includes(job.status) && Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 250)); job = await api.job(uploaded.job_id);
  }
  evidence.job = job; await save(); expect(job.status, JSON.stringify(job)).toBe("COMPLETED");
  const read = async () => (await api.fields(uploaded.document_id)).find((field) => field.field_name === "total_amount")!;
  const initial = await read(); expect(initial.review_seq).toBe(0);
  expect(await api.fieldReviewsPage(uploaded.document_id, initial.id)).toEqual({ items: [], next_cursor: null });
  const receipts = [];
  for (let seq = 0; seq < 55; seq++) receipts.push(await api.review(uploaded.document_id, initial.id, {
    action: "correct", expected_seq: seq, value: `9007199254740993.${String(seq + 1).padStart(2, "0")}`, reason_code: "wrong_value", comment: `Synthetic history decision ${seq + 1}`,
  }));
  evidence.receipts = receipts; await save();
  const inline = await read(); evidence.inline = inline; await save();
  expect(inline.review_seq).toBe(55); expect(inline.reviews_truncated).toBe(true);
  expect(inline.reviews.map((review) => review.seq)).toEqual(Array.from({ length: 20 }, (_, i) => i + 36));
  const first = await api.fieldReviewsPage(uploaded.document_id, initial.id); evidence.first_page = first; await save();
  expect(first.items.map((review) => review.seq)).toEqual(Array.from({ length: 50 }, (_, i) => 55 - i)); expect(first.next_cursor).toBeTruthy();
  const appended = await api.review(uploaded.document_id, initial.id, { action: "correct", expected_seq: 55, value: "9007199254740993.56", reason_code: "wrong_value", comment: "Synthetic decision appended after first page" });
  const second = await api.fieldReviewsPage(uploaded.document_id, initial.id, first.next_cursor); evidence.second_page = second; evidence.appended = appended; await save();
  expect(second.items.map((review) => review.seq)).toEqual([5, 4, 3, 2, 1]); expect(second.next_cursor).toBeNull();
  expect([...first.items, ...second.items].map((review) => review.id)).toEqual(receipts.toReversed().map((review) => review.id));
  expect(second.items.at(-1)!.corrected_value).toBe("9007199254740993.01");
  const refreshed = await api.fieldReviewsPage(uploaded.document_id, initial.id); const current = await read();
  evidence.refreshed_page = refreshed; evidence.current = current; await save();
  expect(refreshed.items[0].id).toBe(appended.id); expect(current.current_value).toBe("9007199254740993.56"); expect(current.normalized_value).toBe(initial.normalized_value);
  expect(receipts[0].corrected_value).toBe("9007199254740993.01");
});
