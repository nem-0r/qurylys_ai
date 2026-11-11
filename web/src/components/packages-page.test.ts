// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, USE_MOCKS } from "@/lib/api/client";
import { packagesApi, type Checklist, type PackageRun } from "@/lib/api/packages";
import { apiErrorCopy } from "@/lib/api-error-copy";
import { dictionaries } from "@/lib/locale-store";
import { packageCopy } from "@/lib/packages-copy";
import { LocalePreview } from "./i18n-provider";
import { PackagesPage } from "./packages-page";
vi.mock("./providers", () => ({ useWorkspace: () => ({ projectId: "p", projects: [], isPending: false, isError: false }) }));
const template: Checklist = { id: "template", project_id: "p", name: "User list", version: 1, parent_id: null, source: null, user_defined: true, items: [{ kind: "contract", label: "Contract", min_count: 1 }, { kind: "boq", label: "BoQ", min_count: 1 }] };
const snapshot: PackageRun["snapshot"] = { template, classification_only: false, page_scope: "first_page_only", requirements: [{ ...template.items[0], row_id: "req1", found_count: 1, status: "present" }, { ...template.items[1], row_id: "req2", found_count: 0, status: "missing" }], documents: [{ row_id: "docrow", document_id: "doc/a", filename: "synthetic.pdf", sha256: "a".repeat(64), classification: "contract", status: "classified", reason: "title_match", evidence: [{ source: "page_text", page_no: 1, bbox: [1, 2, 20, 30], page_width: 600, page_height: 800, text: "CONTRACT synthetic" }] }] };
const run: PackageRun = { id: "run", project_id: "p", status: "completed", classifier_version: "package-title-1", created_at: "2026-11-06T00:00:00Z", snapshot, current: structuredClone(snapshot) };
let root: Root; let host: HTMLDivElement; let client: QueryClient;
async function flush() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); }); }
async function show(locale: "ru" | "kk") { await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(PackagesPage))))); await flush(); }
async function change(select: HTMLSelectElement, value: string) { await act(async () => { select.value = value; select.dispatchEvent(new Event("change", { bubbles: true })); }); }
async function click(text: string) { const button = [...host.querySelectorAll("button")].find((b) => b.textContent === text); expect(button).toBeTruthy(); await act(async () => button!.click()); await flush(); }
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true); vi.stubGlobal("FormData", window.FormData);
  client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  vi.spyOn(packagesApi, "templates").mockResolvedValue([template]); vi.spyOn(packagesApi, "runs").mockResolvedValue([]);
  vi.spyOn(packagesApi, "start").mockResolvedValue(run); vi.spyOn(packagesApi, "run").mockResolvedValue(run);
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
describe.skipIf(USE_MOCKS).each(["ru", "kk"] as const)("%s package workflow", (locale) => {
  const c = packageCopy(locale);
  it("starts a selected user checklist and presents real source links, missing item and scope", async () => {
    await show(locale); await change(host.querySelector('select[name="package-template"]')!, template.id); await click(c.start);
    expect(packagesApi.start).toHaveBeenCalledExactlyOnceWith("p", "template");
    expect(host.textContent).toContain(c.missing); expect(host.textContent).toContain(c.scope); expect(host.textContent).toContain("User list v1");
    const link = host.querySelector<HTMLAnchorElement>('a[href*="analyzer"]')!; expect(link).toBeTruthy();
    const params = new URL(link.href).searchParams; expect(params.get("document")).toBe("doc/a"); expect(params.get("page")).toBe("1"); expect(params.get("bbox")).toBe("1,2,20,30");
    expect(host.textContent).not.toContain("undefined");
  });
  it("submits a reviewer reclassification with displayed sequence and keeps immutable source separately", async () => {
    const changed = structuredClone(run); changed.current.documents[0].classification = "boq"; changed.current.documents[0].review_seq = 1; changed.current.documents[0].decision_action = "reclassify";
    const decide = vi.spyOn(packagesApi, "decide").mockResolvedValue(changed);
    await show(locale); await click(c.start);
    let article = [...host.querySelectorAll("article")].find((node) => node.querySelector("h4")?.textContent === "synthetic.pdf")!;
    await change(article.querySelector('select[name="decision"]')!, "reclassify");
    await change(article.querySelector('select[name="classification"]')!, "boq");
    article.querySelector<HTMLTextAreaElement>("textarea")!.value = "Manual review";
    await act(async () => article.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }))); await flush();
    expect(decide).toHaveBeenCalledExactlyOnceWith("p", "run", "docrow", { action: "reclassify", expected_seq: 0, classification: "boq", comment: "Manual review" });
    article = [...host.querySelectorAll("article")].find((node) => node.querySelector("h4")?.textContent === "synthetic.pdf")!;
    expect(article.textContent).toContain(c.reclassified); expect(run.snapshot.documents[0].classification).toBe("contract");
  });
  it("preserves a draft across a concurrent decision and requires reopening the latest version", async () => {
    const decide = vi.spyOn(packagesApi, "decide").mockResolvedValue(run);
    await show(locale); await click(c.start);
    const article = () => [...host.querySelectorAll("article")].find((node) => node.querySelector("h4")?.textContent === "synthetic.pdf")!;
    await change(article().querySelector('select[name="decision"]')!, "reclassify");
    await change(article().querySelector('select[name="classification"]')!, "boq");
    const draft = article().querySelector<HTMLTextAreaElement>("textarea")!;
    await act(async () => { draft.value = "Unsaved synthetic review"; draft.dispatchEvent(new Event("input", { bubbles: true })); });
    const newer = structuredClone(run);
    newer.current.documents[0].review_seq = 1;
    newer.current.documents[0].classification = "drawing";
    await act(async () => { client.setQueryData(["package-run", "p", "run"], newer); }); await flush();
    expect(article().querySelector<HTMLTextAreaElement>("textarea")!.value).toBe("Unsaved synthetic review");
    expect(article().querySelector<HTMLSelectElement>('select[name="classification"]')!.value).toBe("boq");
    expect(article().querySelector('[role="alert"]')?.textContent).toBe(c.decisionChanged);
    await act(async () => article().querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(decide).not.toHaveBeenCalled();
    await click(c.newDecision);
    expect(article().querySelector<HTMLTextAreaElement>("textarea")!.value).toBe("");
    expect(article().querySelector('[role="alert"]')).toBeNull();
    await act(async () => article().querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }))); await flush();
    expect(decide).toHaveBeenCalledExactlyOnceWith("p", "run", "docrow", { action: "confirm", expected_seq: 1, comment: undefined });
  });
  it("refreshes after a stale-sequence error without replaying the decision", async () => {
    const decide = vi.spyOn(packagesApi, "decide").mockRejectedValue(new ApiError(409, { title: "Package decision changed", status: 409 }));
    await show(locale); await click(c.start);
    const form = host.querySelector("article form")!;
    await act(async () => { form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }); await flush();
    expect(decide).toHaveBeenCalledTimes(1); expect(host.querySelector('[role="alert"]')).toBeTruthy(); expect(packagesApi.run).toHaveBeenCalledWith("p", "run");
  });
  it.each([false, true])("preserves drafts through failed readback, then reconciles committed=%s", async (committed) => {
    const decide = vi.spyOn(packagesApi, "decide").mockRejectedValue(new TypeError("Lost response"));
    vi.mocked(packagesApi.run).mockRejectedValue(new TypeError("Readback unavailable"));
    await show(locale); await click(c.start);
    const article = () => host.querySelector("article")!;
    const draft = article().querySelector<HTMLTextAreaElement>("textarea")!;
    await act(async () => {
      draft.value = "Preserve uncertain decision";
      draft.dispatchEvent(new Event("input", { bubbles: true }));
      article().querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    }); await flush();
    expect(decide).toHaveBeenCalledTimes(1);
    expect(article()).toBeTruthy();
    expect(article().querySelector<HTMLTextAreaElement>("textarea")!.value).toBe("Preserve uncertain decision");
    expect(article().querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(true);
    expect(host.textContent).toContain(c.decisionUncertain);
    const recovered = structuredClone(run);
    if (committed) recovered.current.requirements[0].review_seq = 1;
    vi.mocked(packagesApi.run).mockResolvedValue(recovered);
    const retry = host.querySelector<HTMLButtonElement>('.feedback.error button');
    expect(retry).toBeTruthy();
    await act(async () => retry!.click()); await flush();
    expect(article().querySelector<HTMLTextAreaElement>("textarea")!.value).toBe("Preserve uncertain decision");
    expect(article().querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(committed);
    if (committed) expect(article().querySelector('[role="alert"]')?.textContent).toBe(c.decisionChanged);
    expect(decide).toHaveBeenCalledTimes(1);
  });
  it.each([401, 403, 404])("hides a cached report after %s through failed retries until its GET succeeds", async (status) => {
    const decide = vi.spyOn(packagesApi, "decide");
    await show(locale); await click(c.start);
    expect(host.textContent).toContain("synthetic.pdf");
    const key = ["package-run", "p", "run"];
    vi.mocked(packagesApi.run).mockRejectedValue(new ApiError(status, { status, title: "Synthetic refusal" }));
    await act(async () => { await client.refetchQueries({ queryKey: key, exact: true }); }); await flush();
    const hidden = () => {
      expect(host.textContent).not.toContain("synthetic.pdf");
      expect(host.textContent).not.toContain("CONTRACT synthetic");
      expect(host.querySelector('a[href*="analyzer"]')).toBeNull();
      expect(host.querySelector("article form")).toBeNull();
      expect(host.textContent).toContain(apiErrorCopy({ status, title: "Synthetic refusal" }, locale));
    };
    hidden();
    // Success elsewhere and an outage retry cannot authorize this snapshot.
    await act(async () => { client.setQueryData(["package-templates", "p"], [template]); }); await flush();
    hidden();
    const retry = () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === dictionaries[locale].common.retry)!;
    vi.mocked(packagesApi.run).mockRejectedValue(new ApiError(503, { status: 503, title: "Synthetic retry outage" }));
    await act(async () => retry().click()); await flush();
    hidden();
    vi.mocked(packagesApi.run).mockResolvedValue(run);
    await act(async () => retry().click()); await flush();
    expect(host.textContent).toContain("synthetic.pdf");
    expect(host.querySelector<HTMLButtonElement>('article button[type="submit"]')!.disabled).toBe(false);
    expect(decide).not.toHaveBeenCalled();
  });
  it("keeps a rejected draft and clears only the successfully saved row", async () => {
    const saved = structuredClone(run); saved.current.requirements[0].review_seq = 1;
    const decide = vi.spyOn(packagesApi, "decide")
      .mockRejectedValueOnce(new ApiError(422, { title: "Invalid decision", status: 422 }))
      .mockResolvedValueOnce(saved);
    await show(locale); await click(c.start);
    const articles = host.querySelectorAll("article");
    const form = articles[0].querySelector("form")!;
    const draft = articles[0].querySelector<HTMLTextAreaElement>("textarea")!;
    const sibling = articles[1].querySelector<HTMLTextAreaElement>("textarea")!;
    await act(async () => {
      draft.value = "Retain on refusal"; draft.dispatchEvent(new Event("input", { bubbles: true }));
      sibling.value = "Separate draft"; sibling.dispatchEvent(new Event("input", { bubbles: true }));
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    }); await flush();
    expect(draft.value).toBe("Retain on refusal");
    await act(async () => form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }))); await flush();
    expect(decide).toHaveBeenCalledTimes(2);
    expect(draft.value).toBe("");
    expect(sibling.value).toBe("Separate draft");
    expect(articles[0].querySelector('[role="alert"]')).toBeNull();
  });
  it("blocks a requirement draft when reclassification changes its count without a new requirement sequence", async () => {
    const decide = vi.spyOn(packagesApi, "decide");
    await show(locale); await click(c.start);
    const article = host.querySelector("article")!;
    const draft = article.querySelector<HTMLTextAreaElement>("textarea")!;
    await act(async () => { draft.value = "Reviewed one document"; draft.dispatchEvent(new Event("input", { bubbles: true })); });
    const newer = structuredClone(run);
    newer.current.requirements[0].found_count = 0;
    newer.current.requirements[0].status = "missing";
    await act(async () => { client.setQueryData(["package-run", "p", "run"], newer); }); await flush();
    expect(draft.value).toBe("Reviewed one document");
    expect(article.querySelector('[role="alert"]')?.textContent).toBe(c.decisionChanged);
    await act(async () => article.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(decide).not.toHaveBeenCalled();
  });
});

it.skipIf(USE_MOCKS)("does not show a completeness verdict or required rows without a template", async () => {
  const classificationOnly = structuredClone(run); classificationOnly.current.template = null; classificationOnly.current.requirements = []; classificationOnly.current.classification_only = true;
  classificationOnly.snapshot = structuredClone(classificationOnly.current);
  vi.mocked(packagesApi.start).mockResolvedValueOnce(classificationOnly);
  await show("ru"); await click(packageCopy("ru").start);
  expect(packagesApi.start).toHaveBeenCalledExactlyOnceWith("p", null);
  expect(host.textContent).toContain(packageCopy("ru").none);
  expect(host.textContent).not.toContain(packageCopy("ru").requirements);
  expect(host.textContent).not.toContain(packageCopy("ru").missing);
});

it.skipIf(USE_MOCKS)("creates a checklist and saves a new immutable version through separate API calls", async () => {
  const c = packageCopy("ru");
  const created = { ...template, id: "created", name: "My checklist", items: [{ kind: "contract" as const, label: c.kinds.contract, min_count: 1 }] };
  const create = vi.spyOn(packagesApi, "createTemplate").mockResolvedValue(created);
  vi.mocked(packagesApi.templates).mockResolvedValueOnce([template]).mockResolvedValue([created, template]);
  await show("ru");
  let form = host.querySelector<HTMLFormElement>(`form[aria-label="${c.user}"]`)!;
  form.querySelector<HTMLInputElement>('input[name="name"]')!.value = "My checklist";
  await act(async () => form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }))); await flush();
  expect(create).toHaveBeenCalledExactlyOnceWith("p", { name: "My checklist", source: null, items: created.items }, undefined);
  await change(host.querySelector('select[name="package-template"]')!, template.id);
  await click(c.version);
  form = host.querySelector<HTMLFormElement>(`form[aria-label="${c.user}"]`)!;
  expect(form.querySelector<HTMLInputElement>('input[name="name"]')!.readOnly).toBe(true);
  await act(async () => form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }))); await flush();
  expect(create).toHaveBeenLastCalledWith("p", expect.objectContaining({ name: template.name }), template.id);
});


it.runIf(USE_MOCKS)("marks package checks unavailable in mock mode without calling real APIs", async () => {
  await show("ru");
  expect(host.textContent).toContain(packageCopy("ru").mock);
  expect(packagesApi.templates).not.toHaveBeenCalled();
  expect(packagesApi.runs).not.toHaveBeenCalled();
  expect(packagesApi.start).not.toHaveBeenCalled();
});
