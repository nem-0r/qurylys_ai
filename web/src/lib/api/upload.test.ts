// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { uploadPdf } from "./upload";
import { ApiError, api } from "./client";

class FakeXHR extends EventTarget {
  static latest: FakeXHR;
  upload = new EventTarget();
  status = 0;
  responseText = "";
  timeout = 0;
  withCredentials = false;
  open = vi.fn();
  setRequestHeader = vi.fn();
  send = vi.fn();
  constructor() { super(); FakeXHR.latest = this; }
  finish(status: number, body: string) { this.status = status; this.responseText = body; this.dispatchEvent(new Event("load")); }
}
const file = new File(["%PDF-fixture"], "synthetic.pdf", { type: "application/pdf" });
beforeEach(() => {
  FakeXHR.latest = undefined as unknown as FakeXHR;
  vi.stubGlobal("XMLHttpRequest", FakeXHR);
});
afterEach(() => vi.unstubAllGlobals());
describe("same-origin upload transport", () => {
  it("uses multipart, exact selection key and no browser bearer token", async () => {
    const onProgress = vi.fn();
    const result = uploadPdf("project/one", file, "boq", "selection-key", { onProgress });
    const xhr = FakeXHR.latest;
    expect(xhr.open).toHaveBeenCalledWith("POST", "/api/v1/projects/project%2Fone/documents");
    expect(xhr.withCredentials).toBe(true);
    expect(xhr.setRequestHeader.mock.calls).toEqual([["Idempotency-Key", "selection-key"]]);
    const form = xhr.send.mock.calls[0][0] as FormData;
    expect(form.get("file")).toBe(file); expect(form.get("doc_type")).toBe("boq");
    xhr.upload.dispatchEvent(new ProgressEvent("progress", { loaded: 20, total: 80, lengthComputable: true }));
    expect(onProgress).toHaveBeenLastCalledWith({ loaded: 20, total: 80, percent: 25 });
    xhr.upload.dispatchEvent(new ProgressEvent("progress", { loaded: 30 }));
    expect(onProgress).toHaveBeenLastCalledWith({ loaded: 30, total: null, percent: null });
    xhr.finish(202, JSON.stringify({ document_id: "doc", job_id: "job" }));
    await expect(result).resolves.toEqual({ document_id: "doc", job_id: "job" });
  });
  it("preserves problem details and duplicate links on HTTP failures", async () => {
    const promise = uploadPdf("p", file, "contract", "k", { onProgress: vi.fn() });
    const assertion = expect(promise).rejects.toMatchObject({ status: 409, problem: { existing_id: "original", code: "E_DUPLICATE" } });
    FakeXHR.latest.finish(409, JSON.stringify({ title: "Duplicate", code: "E_DUPLICATE", existing_id: "original" }));
    await assertion;
  });
  it("handles non-JSON HTTP errors as ApiError", async () => {
    const promise = uploadPdf("p", file, "contract", "k", { onProgress: vi.fn() });
    const assertion = expect(promise).rejects.toBeInstanceOf(ApiError);
    FakeXHR.latest.finish(502, "Bad gateway"); await assertion;
  });
  it.each(["error", "timeout", "abort"])("settles %s once without retrying", async (event) => {
    const promise = uploadPdf("p", file, "contract", "k", { onProgress: vi.fn() });
    const assertion = expect(promise).rejects.toBeInstanceOf(Error);
    FakeXHR.latest.dispatchEvent(new Event(event)); await assertion;
    expect(FakeXHR.latest.send).toHaveBeenCalledTimes(1);
  });
  it("rejects an invalid success body", async () => {
    const promise = uploadPdf("p", file, "contract", "k", { onProgress: vi.fn() });
    const assertion = expect(promise).rejects.toThrow("Invalid upload response");
    FakeXHR.latest.finish(202, "not JSON"); await assertion;
  });
  it("routes the client progress option through XHR", async () => {
    const promise = api.upload("p", file, "contract", "action-key", { onProgress: vi.fn() });
    await vi.waitFor(() => expect(FakeXHR.latest.open).toHaveBeenCalled());
    FakeXHR.latest.finish(202, JSON.stringify({ document_id: "doc" }));
    await expect(promise).resolves.toMatchObject({ document_id: "doc" });
  });
});
