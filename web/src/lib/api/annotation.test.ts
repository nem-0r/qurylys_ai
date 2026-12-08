import { afterEach, expect, it, vi } from "vitest";
import { annotationApi, saveLabelBatches } from "./annotation";
import { ApiError } from "./client";
import type { LabelsSubmit } from "./annotation-types";

const input = (count: number, submit = false): LabelsSubmit => ({
  annotator: "Synthetic batch tester", role: "A", submit,
  labels: Array.from({ length: count }, (_, i) => ({ field_name: "description", line_key: `p1:r${i + 1}`, flag: "value", raw_value: `Synthetic ${i}` })),
});
afterEach(() => vi.restoreAllMocks());

it("reports only the attempted uncertain portion, without acknowledging it or later unsent rows", async () => {
  const save = vi.spyOn(annotationApi, "saveLabels").mockRejectedValue(new TypeError("Synthetic response lost"));
  const acknowledged = vi.fn(), uncertain = vi.fn();
  const body = input(4001);
  await expect(saveLabelBatches("t", "d", body, acknowledged, uncertain)).rejects.toThrow("Synthetic response lost");
  expect(save).toHaveBeenCalledOnce();
  expect(acknowledged).not.toHaveBeenCalled();
  expect(uncertain).toHaveBeenCalledExactlyOnceWith(body.labels.slice(0, 2000));
});

it("does not classify a definite validation refusal as an uncertain write", async () => {
  vi.spyOn(annotationApi, "saveLabels").mockRejectedValue(new ApiError(422, { status: 422, title: "Invalid" }));
  const acknowledged = vi.fn(), uncertain = vi.fn();
  await expect(saveLabelBatches("t", "d", input(1), acknowledged, uncertain)).rejects.toMatchObject({ status: 422 });
  expect(acknowledged).not.toHaveBeenCalled();
  expect(uncertain).not.toHaveBeenCalled();
});

it.each([false, true])("keeps a bounded request unchanged (submit=%s)", async (submit) => {
  const body = input(2000, submit);
  const save = vi.spyOn(annotationApi, "saveLabels").mockResolvedValue({ saved: [], submitted: submit });
  const acknowledged = vi.fn();
  await saveLabelBatches("t", "d", body, acknowledged);
  expect(save).toHaveBeenCalledExactlyOnceWith("t", "d", body);
  expect(acknowledged).toHaveBeenCalledExactlyOnceWith(body.labels);
});

it.each([false, true])("saves 2002 labels sequentially and only finalizes the last portion (submit=%s)", async (submit) => {
  const body = input(2002, submit);
  let release!: () => void;
  const save = vi.spyOn(annotationApi, "saveLabels")
    .mockImplementationOnce(() => new Promise((resolve) => { release = () => resolve({ saved: [], submitted: false }); }))
    .mockResolvedValueOnce({ saved: [], submitted: submit });
  const acknowledged = vi.fn();
  const result = saveLabelBatches("t", "d", body, acknowledged);
  expect(save).toHaveBeenCalledTimes(1);
  expect(acknowledged).not.toHaveBeenCalled();
  release();
  expect((await result).submitted).toBe(submit);
  expect(save.mock.calls.map(([, , part]) => [part.labels.length, part.submit])).toEqual([[2000, false], [2, submit]]);
  expect(save.mock.calls.flatMap(([, , part]) => part.labels)).toEqual(body.labels);
  expect(acknowledged.mock.calls.flatMap(([labels]) => labels)).toEqual(body.labels);
});

it.each([new TypeError("offline"), new ApiError(422, { status: 422, title: "Invalid", type: "urn:qurylys:invalid-label" })])("preserves acknowledged portions and stops immediately on %s", async (failure) => {
  const save = vi.spyOn(annotationApi, "saveLabels").mockResolvedValueOnce({ saved: [], submitted: false }).mockRejectedValueOnce(failure);
  const acknowledged = vi.fn();
  const body = input(4001, true);
  await expect(saveLabelBatches("t", "d", body, acknowledged)).rejects.toBe(failure);
  expect(save).toHaveBeenCalledTimes(2);
  expect(acknowledged).toHaveBeenCalledExactlyOnceWith(body.labels.slice(0, 2000));
  expect(save.mock.calls.every(([, , part]) => !part.submit)).toBe(true);
});

it("stops when another tab already submitted, without acknowledging unsent values", async () => {
  const save = vi.spyOn(annotationApi, "saveLabels").mockResolvedValue({ saved: [], submitted: true });
  const acknowledged = vi.fn();
  await expect(saveLabelBatches("t", "d", input(4001, true), acknowledged)).rejects.toMatchObject({ status: 409, problem: { type: "urn:qurylys:assignment-already-submitted" } });
  expect(save).toHaveBeenCalledOnce();
  expect(acknowledged).toHaveBeenCalledOnce();
});


it("accepts a large finalization response without treating the committed submission as failed", async () => {
  // Finalization returns submitted copies of ALL earlier server heads, not only
  // the <=2000 labels in the last request. A valid response can exceed the JS
  // function-argument limit even when every request remains bounded.
  const label = { id: "synthetic-head" } as import("./annotation-types").LabelOut;
  const finalized = Array.from({ length: 150000 }, () => label);
  const save = vi.spyOn(annotationApi, "saveLabels")
    .mockResolvedValueOnce({ saved: [], submitted: false })
    .mockResolvedValueOnce({ saved: finalized, submitted: true });
  const acknowledged = vi.fn();
  const result = await saveLabelBatches("t", "d", input(2001, true), acknowledged);
  expect(result.submitted).toBe(true);
  expect(result.saved).toEqual(finalized);
  expect(save.mock.calls.map(([, , part]) => part.labels.length)).toEqual([2000, 1]);
  expect(acknowledged).toHaveBeenCalledTimes(2);
});
