import { API_URL } from "./live-transport";
/** Real HTTP field-review checks on a new synthetic project; no model calls. */
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { expect, it } from "vitest";
import { api, USE_MOCKS } from "../src/lib/api/client";

it("preserves competing corrections, append-only history and corrected values on repeated approval", async () => {
  expect(USE_MOCKS).toBe(false);
  expect(API_URL).toBe("http://localhost:8001");
  const project = await api.createProject({ name: "Field review web smoke (synthetic)", description: "Synthetic field-review transport regression; no hosted calls", allow_hosted_llm: false });
  const bytes = await readFile(new URL("../public/demo-contract.pdf", import.meta.url));
  const uploaded = await api.upload(project.id, new File([bytes], "synthetic-field-review.pdf", { type: "application/pdf" }), "contract");
  const evidence: Record<string, unknown> = { project_id: project.id, document_id: uploaded.document_id, job_id: uploaded.job_id, note: "Real HTTP on port 8001; synthetic fixture only. No inline processing, model requests or backend edits. This checks transport/worker output, not browser interaction." };
  const directory = new URL("../.smoke/", import.meta.url);
  await mkdir(directory, { recursive: true });
  const save = () => writeFile(new URL("field-reviews-api-smoke.json", directory), JSON.stringify(evidence, null, 2));
  await save();
  let job = await api.job(uploaded.job_id);
  const deadline = Date.now() + 30_000;
  while (["PENDING", "QUEUED", "PROCESSING", "RETRYING"].includes(job.status) && Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 250));
    job = await api.job(uploaded.job_id);
  }
  evidence.job = job; await save();
  expect(job.status, JSON.stringify(job)).toBe("COMPLETED");
  const read = async () => (await api.fields(uploaded.document_id)).find((field) => field.field_name === "total_amount")!;
  const initial = await read();
  expect(initial?.value_type).toBe("decimal");
  expect(initial.review_seq).toBe(0);
  const first = await api.review(uploaded.document_id, initial.id, { action: "correct", expected_seq: initial.review_seq, value: "9007199254740993.01", reason_code: "wrong_value", comment: "Synthetic competing reviewer" });
  await expect(api.review(uploaded.document_id, initial.id, { action: "correct", expected_seq: initial.review_seq, value: "9007199254740993.02", reason_code: "wrong_value", comment: "Synthetic stale editor" })).rejects.toMatchObject({ status: 409 });
  const competing = await read();
  expect(competing.current_value).toBe("9007199254740993.01");
  expect(competing.review_seq).toBe(first.seq);
  expect(competing.reviews).toHaveLength(1);
  const second = await api.review(uploaded.document_id, initial.id, { action: "correct", expected_seq: competing.review_seq, value: "9007199254740993.02", reason_code: "wrong_value", comment: "Synthetic explicitly reopened editor" });
  const corrected = await read();
  expect(corrected.current_value).toBe("9007199254740993.02");
  expect(corrected.normalized_value).toBe(initial.normalized_value);
  expect(corrected.reviews.map((review) => review.seq)).toEqual([first.seq, second.seq]);
  evidence.stale_correction = { status: 409, value_preserved: competing.current_value, history_length: competing.reviews.length };
  evidence.reopened_correction = corrected;
  const approved = await api.review(uploaded.document_id, initial.id, { action: "approve", expected_seq: corrected.review_seq });
  const afterApproval = await read();
  expect(afterApproval.current_value).toBe(corrected.current_value);
  const repeated = await api.review(uploaded.document_id, initial.id, { action: "approve", expected_seq: approved.seq });
  const afterRepeatedApproval = await read();
  evidence.approval = { approved, after: afterApproval, repeated, after_repeated: afterRepeatedApproval };
  await save();
  expect(afterRepeatedApproval.current_value, "Repeated approval must retain the reviewed correction").toBe(corrected.current_value);
});
