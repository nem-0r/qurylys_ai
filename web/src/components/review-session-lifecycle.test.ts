// @vitest-environment jsdom
import { apiErrorCopy } from "@/lib/api-error-copy";
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest";
import { api, ApiError } from "@/lib/api/client";
import type { ReviewSession } from "@/lib/api/review-types";
import { dictionaries, type Locale } from "@/lib/locale-store";
import { LocalePreview } from "./i18n-provider";

const navigation = vi.hoisted(() => ({ project: "project-a", session: "", push: vi.fn(), select: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: navigation.push }),
  useSearchParams: () => new URLSearchParams({ project: navigation.project, session: navigation.session }),
}));
vi.mock("./providers", () => {
  const projects = [{ id: "project-a", name: "Synthetic A" }, { id: "project-b", name: "Synthetic B" }];
  return { useWorkspace: () => ({ projects, projectId: navigation.project, setProjectId: navigation.select, isPending: false, isError: false }) };
});
import { ReviewSessionsPage } from "./review-session";

const initial: ReviewSession = {
  session_id: "session-a", project_id: "project-a", status: "pending_decision", report: null, history: [],
  progress: { iteration: 1, decisions_made: 0, decisions_applied: 0, open_in_queue: 1, validation_status: "completed" },
  pending: {
    type: "finding_review", session_id: "session-a", evidence: [], model_suggestion: null,
    allowed_decisions: ["confirm", "dismiss"], suggested_action: { decision: "confirm", source: "rule" },
    progress: { decisions_made: 0, open_in_queue: 1 },
    finding: { id: "finding-a", subject_key: "key", rule_id: "rule", category: "requires_review", severity: "warning", explanation: "Synthetic finding A", expected: null, actual: null, details: {}, affected_fields: [], affected_lines: [], document_id: null, status: "open", version: 1, field_ids: [] },
  },
};
const completed: ReviewSession = { ...initial, status: "completed", pending: null, progress: { ...initial.progress, decisions_made: 1, decisions_applied: 1, open_in_queue: 0 } };
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}
let root: Root, container: HTMLDivElement, client: QueryClient;
let start: MockInstance<typeof api.startReview>, resume: MockInstance<typeof api.resumeReview>, read: MockInstance<typeof api.reviewSession>;
async function show(project = "project-a", session = "", locale: Locale = "ru") {
  navigation.project = project; navigation.session = session;
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(ReviewSessionsPage)))));
  await flush();
}
function button(text: string) {
  const node = [...container.querySelectorAll<HTMLButtonElement>("button")].find((node) => node.textContent === text);
  if (!node) throw new Error(`Missing button: ${text}`);
  return node;
}
function submit() { container.querySelector(".review-pending form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }
async function flush() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); }); }
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true); vi.stubGlobal("FormData", window.FormData);
  navigation.push.mockReset(); navigation.select.mockReset();
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  start = vi.spyOn(api, "startReview").mockResolvedValue(initial);
  resume = vi.spyOn(api, "resumeReview").mockResolvedValue(completed);
  read = vi.spyOn(api, "reviewSession").mockResolvedValue(initial);
  container = document.createElement("div"); document.body.append(container); root = createRoot(container);
});
afterEach(async () => {
  await act(async () => root.unmount()); client.clear(); container.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
});

describe("review session action lifecycle", () => {
  it("recovers only explicitly resumable sessions and prevents duplicate recovery", async () => {
    read.mockResolvedValue({ ...initial, status: "stalled", pending: null, resumable: true });
    const response = deferred<ReviewSession>();
    const recover = vi.spyOn(api, "recoverReview").mockReturnValue(response.promise);
    await show("project-a", "session-a");
    const trigger = button("Восстановить сессию");
    await act(async () => { trigger.click(); trigger.click(); });
    expect(recover).toHaveBeenCalledExactlyOnceWith("session-a");
    await act(async () => response.resolve(initial)); await flush();
    expect(container.querySelector(".review-pending")).not.toBeNull();
    expect(container.textContent).not.toContain("Восстановить сессию");
  });
  it("offers recovery with a localized message for resumable failed sessions", async () => {
    read.mockResolvedValue({ ...initial, status: "failed", pending: null, resumable: true, error: "model crashed" });
    await show("project-a", "session-a");
    expect(container.textContent).not.toContain("model crashed");
    expect(container.textContent).toContain("Сервер не смог завершить запуск сессии.");
    expect(button("Восстановить сессию")).toBeTruthy();
  });
  it("polls while starting and stops once the session leaves starting", async () => {
    read.mockResolvedValueOnce({ ...initial, status: "starting", pending: null }).mockResolvedValue(initial);
    await show("project-a", "session-a");
    expect(container.querySelector("progress")).not.toBeNull();
    expect(read).toHaveBeenCalledTimes(1);
    await act(async () => { await new Promise((r) => setTimeout(r, 1200)); }); await flush();
    expect(read).toHaveBeenCalledTimes(2);
    expect(container.querySelector("progress")).toBeNull();
    expect(container.querySelector(".review-pending")).not.toBeNull();
    await act(async () => { await new Promise((r) => setTimeout(r, 3300)); });
    expect(read).toHaveBeenCalledTimes(2);
  }, 10000);
  it("does not offer recovery without a recoverable checkpoint", async () => {
    read.mockResolvedValue({ ...initial, status: "stalled", pending: null, resumable: false });
    await show("project-a", "session-a");
    expect(container.textContent).not.toContain("Восстановить сессию");
  });
  it("sends only one start for rapid clicks before the pending render", async () => {
    const response = deferred<ReviewSession>(); start.mockReturnValue(response.promise);
    await show(); const trigger = button(dictionaries.ru.reviewSession.start);
    await act(async () => { trigger.click(); trigger.click(); }); await flush();
    expect(start).toHaveBeenCalledExactlyOnceWith("project-a", expect.any(String));
    expect(container.querySelector(".review-session")?.getAttribute("aria-busy")).toBe("true");
    await act(async () => response.resolve(initial)); await flush();
  });
  it("records a late start without navigating back after switching projects", async () => {
    const response = deferred<ReviewSession>(); start.mockReturnValue(response.promise);
    await show(); await act(async () => button(dictionaries.ru.reviewSession.start).click());
    await show("project-b");
    await act(async () => response.resolve(initial)); await flush();
    expect(navigation.push).not.toHaveBeenCalled();
    expect(client.getQueryData(["review-session", "project-a", "session-a"])).toEqual(initial);
    expect(container.textContent).not.toContain("Synthetic finding A");
  });
  it("does not navigate after the starting page unmounts", async () => {
    const response = deferred<ReviewSession>(); start.mockReturnValue(response.promise);
    await show(); await act(async () => button(dictionaries.ru.reviewSession.start).click());
    await act(async () => root.render(null)); await act(async () => response.resolve(initial)); await flush();
    expect(navigation.push).not.toHaveBeenCalled();
    expect(client.getQueryData(["review-session", "project-a", "session-a"])).toEqual(initial);
  });
  it("cannot replace a newly restored session with an older start receipt", async () => {
    const response = deferred<ReviewSession>(); start.mockReturnValue(response.promise);
    await show(); await act(async () => button(dictionaries.ru.reviewSession.start).click());
    const other = { ...completed, session_id: "session-b" }; read.mockResolvedValue(other);
    await show("project-a", "session-b");
    await act(async () => response.resolve(initial)); await flush();
    expect(navigation.push).not.toHaveBeenCalled();
    expect(client.getQueryData(["review-session", "project-a", "session-b"])).toEqual(other);
  });
  it.each(["ru", "kk"] as const)("keeps a successful start successful when project refresh rejects (%s)", async (locale) => {
    vi.spyOn(client, "invalidateQueries").mockRejectedValue(new Error("Synthetic refresh failed"));
    await show("project-a", "", locale);
    await act(async () => button(dictionaries[locale].reviewSession.start).click()); await flush();
    expect(navigation.push).toHaveBeenCalledExactlyOnceWith("/reviews?project=project-a&session=session-a");
    expect(container.textContent).not.toContain("Synthetic refresh failed");
    expect(client.getQueryData(["review-session", "project-a", "session-a"])).toEqual(initial);
    expect(start).toHaveBeenCalledTimes(1);
  });
  it("holds the synchronous start guard until refresh finishes", async () => {
    const refresh = deferred<void>(); vi.spyOn(client, "invalidateQueries").mockReturnValue(refresh.promise);
    await show(); await act(async () => button(dictionaries.ru.reviewSession.start).click()); await flush();
    expect(button(dictionaries.ru.reviewSession.starting).disabled).toBe(true);
    expect(container.querySelector(".review-session")?.getAttribute("aria-busy")).toBe("true");
    await act(async () => refresh.resolve()); await flush(); expect(start).toHaveBeenCalledTimes(1);
  });
  it("retains a recoverable session link and blocks a second start while routing catches up", async () => {
    await show(); await act(async () => button(dictionaries.ru.reviewSession.start).click()); await flush();
    expect(button(dictionaries.ru.reviewSession.start).disabled).toBe(true);
    expect(container.querySelector('a[href="/reviews?project=project-a&session=session-a"]')?.textContent).toBe(dictionaries.ru.reviewSession.permalink);
    await act(async () => button(dictionaries.ru.reviewSession.start).click()); expect(start).toHaveBeenCalledTimes(1);
  });
  it("allows an explicit start retry after failure, with no stale error on the next project", async () => {
    start.mockRejectedValueOnce(new Error("Synthetic start failed"));
    await show(); await act(async () => button(dictionaries.ru.reviewSession.start).click()); await flush();
    expect(container.textContent).toContain(apiErrorCopy(undefined, "ru"));
    expect(button(dictionaries.ru.reviewSession.start).disabled).toBe(false);
    await act(async () => button(dictionaries.ru.reviewSession.start).click()); await flush();
    expect(start).toHaveBeenCalledTimes(2); expect(container.textContent).not.toContain(apiErrorCopy(undefined, "ru"));
    await show("project-b"); expect(container.textContent).not.toContain(apiErrorCopy(undefined, "ru"));
    expect(button(dictionaries.ru.reviewSession.start).disabled).toBe(false);
  });
  it("sends one displayed decision despite two submit events", async () => {
    const response = deferred<ReviewSession>(); resume.mockReturnValue(response.promise);
    await show("project-a", "session-a");
    await act(async () => { submit(); submit(); }); await flush();
    expect(resume).toHaveBeenCalledExactlyOnceWith("session-a", { decision: "confirm", finding_id: "finding-a", expected_version: 1, comment: null });
    expect(container.querySelector("fieldset")?.disabled).toBe(true);
    await act(async () => response.resolve(completed)); await flush();
  });
  it.each(["ru", "kk"] as const)("preserves a successful decision when cache refresh rejects (%s)", async (locale) => {
    await show("project-a", "session-a", locale);
    vi.spyOn(client, "invalidateQueries").mockRejectedValue(new Error("Synthetic refresh failed"));
    await act(async () => submit()); await flush();
    expect(client.getQueryData(["review-session", "project-a", "session-a"])).toEqual(completed);
    expect(container.querySelector(".review-pending")).toBeNull();
    expect(container.textContent).not.toContain("Synthetic refresh failed");
    expect(container.textContent).not.toContain(dictionaries[locale].reviewSession.reloadError);
    expect(read).toHaveBeenCalledTimes(1);
  });
  it("keeps a late decision receipt in its own session after project navigation", async () => {
    const response = deferred<ReviewSession>(); resume.mockReturnValue(response.promise);
    await show("project-a", "session-a"); await act(async () => submit());
    await show("project-b"); await act(async () => response.resolve(completed)); await flush();
    expect(client.getQueryData(["review-session", "project-a", "session-a"])).toEqual(completed);
    expect(navigation.push).not.toHaveBeenCalled();
    expect(container.textContent).not.toContain("Synthetic finding A");
  });
  it("keeps decisions locked while refreshing the related project data", async () => {
    const refresh = deferred<void>(); vi.spyOn(client, "invalidateQueries").mockReturnValue(refresh.promise);
    await show("project-a", "session-a"); await act(async () => submit()); await flush();
    expect(client.getQueryData(["review-session", "project-a", "session-a"])).toEqual(completed);
    expect(container.querySelector(".review-session")?.getAttribute("aria-busy")).toBe("true");
    expect(button(dictionaries.ru.reviewSession.refresh).disabled).toBe(true);
    await act(async () => refresh.resolve()); await flush();
    expect(container.querySelector(".review-session")?.getAttribute("aria-busy")).toBe("false");
  });
  it("locks decisions through the reconciliation read after an ambiguous failure", async () => {
    const refresh = deferred<ReviewSession>();
    read.mockResolvedValueOnce(initial).mockReturnValueOnce(refresh.promise);
    resume.mockRejectedValueOnce(new ApiError(409, { status: 409, title: "Synthetic conflict" }));
    await show("project-a", "session-a"); await act(async () => submit()); await flush();
    expect(container.querySelector("fieldset")?.disabled).toBe(true);
    await act(async () => submit()); expect(resume).toHaveBeenCalledTimes(1);
    await act(async () => refresh.resolve(completed)); await flush();
    expect(container.querySelector(".review-pending")).toBeNull();
    expect(client.getQueryData(["review-session", "project-a", "session-a"])).toEqual(completed);
  });
  it("shows a failed reconciliation and blocks decisions until an explicit read succeeds", async () => {
    read.mockResolvedValueOnce(initial).mockRejectedValueOnce(new Error("Synthetic read failed"));
    resume.mockRejectedValueOnce(new Error("Synthetic lost response"));
    await show("project-a", "session-a"); await act(async () => submit()); await flush();
    expect(container.querySelector(".review-pending")).not.toBeNull();
    expect(container.querySelector("fieldset")?.disabled).toBe(true);
    await act(async () => submit()); expect(resume).toHaveBeenCalledTimes(1);
    expect(container.textContent).toContain(apiErrorCopy(undefined, "ru"));
    read.mockResolvedValue(completed);
    await act(async () => button(dictionaries.ru.reviewSession.refresh).click()); await flush();
    expect(client.getQueryData(["review-session", "project-a", "session-a"])).toEqual(completed);
    expect(resume).toHaveBeenCalledTimes(1);
  });
  it("never automatically replays a failed start or decision even under global retry defaults", async () => {
    client.setDefaultOptions({ queries: { retry: false }, mutations: { retry: 1, retryDelay: 0 } });
    start.mockRejectedValue(new Error("Synthetic start failed"));
    await show(); await act(async () => button(dictionaries.ru.reviewSession.start).click()); await flush();
    expect(start).toHaveBeenCalledTimes(1);
    resume.mockRejectedValue(new Error("Synthetic decision failed"));
    await show("project-a", "session-a"); await act(async () => submit()); await flush(); expect(resume).toHaveBeenCalledTimes(1);
  });
  it("keeps a pending decision and comment across a locale switch", async () => {
    const response = deferred<ReviewSession>(); resume.mockReturnValue(response.promise);
    await show("project-a", "session-a"); container.querySelector<HTMLTextAreaElement>('textarea[name="comment"]')!.value = "Синтетикалық түсініктеме";
    await act(async () => submit()); await show("project-a", "session-a", "kk");
    expect(container.querySelector<HTMLTextAreaElement>('textarea[name="comment"]')!.value).toBe("Синтетикалық түсініктеме");
    expect(container.querySelector("fieldset")?.disabled).toBe(true);
    await act(async () => response.resolve(completed)); await flush();
    expect(resume).toHaveBeenCalledTimes(1);
  });
});


describe.each(["ru", "kk"] as const)("%s cached session read failure", (locale) => {
  it.each(["unchanged", "completed"] as const)("retains comment and fences submission until %s authoritative retry", async (result) => {
    const text = dictionaries[locale];
    await show("project-a", "session-a", locale);
    const comment = container.querySelector<HTMLTextAreaElement>('textarea[name="comment"]')!;
    comment.value = "Synthetic retained draft"; comment.focus();
    read.mockRejectedValueOnce(new Error("Synthetic failed GET"));
    await act(async () => { await client.refetchQueries({ queryKey: ["review-session", "project-a", "session-a"] }); }); await flush();
    expect(container.querySelector('textarea[name="comment"]')).toBe(comment);
    expect(comment.value).toBe("Synthetic retained draft");
    expect(container.textContent).toContain(text.reviewSession.refreshUncertain);
    expect(document.activeElement).toBe(comment);
    expect(container.querySelector("fieldset")?.disabled).toBe(true);
    await act(async () => submit()); expect(resume).not.toHaveBeenCalled();
    const response = deferred<ReviewSession>(); read.mockReturnValueOnce(response.promise);
    const retry = button(text.common.retry); retry.focus();
    await act(async () => retry.click()); await flush();
    expect(container.querySelector('textarea[name="comment"]')).toBe(comment);
    await act(async () => submit()); expect(resume).not.toHaveBeenCalled();
    await act(async () => response.resolve(result === "unchanged" ? initial : completed)); await flush();
    expect(document.activeElement).toBe(container.querySelector(".review-session"));
    if (result === "unchanged") {
      expect(container.querySelector('textarea[name="comment"]')).toBe(comment);
      expect(comment.value).toBe("Synthetic retained draft");
      expect(container.querySelector("fieldset")?.disabled).toBe(false);
      await act(async () => submit()); await flush();
      expect(resume).toHaveBeenCalledExactlyOnceWith("session-a", expect.objectContaining({ comment: "Synthetic retained draft" }));
    } else {
      expect(container.querySelector(".review-pending")).toBeNull();
      expect(resume).not.toHaveBeenCalled();
    }
  });
});

describe.each(["ru", "kk"] as const)("%s definitive session read refusal", (locale) => {
  it.each([401, 403, 404])("hides cached decisions after HTTP %s until a successful retry", async (status) => {
    await show("project-a", "session-a", locale);
    expect(container.textContent).toContain("Synthetic finding A");
    read.mockRejectedValue(new ApiError(status, { status, title: "Synthetic refused GET" }));
    await act(async () => { await client.refetchQueries({ queryKey: ["review-session", "project-a", "session-a"] }); }); await flush();
    expect(container.querySelector(".review-pending")).toBeNull();
    expect(container.querySelector(".review-session-status")).toBeNull();
    expect(container.querySelector(".finding-history")).toBeNull();
    expect(container.textContent).not.toContain("Synthetic finding A");
    expect(container.textContent).not.toContain(dictionaries[locale].reviewSession.refreshUncertain);
    expect(button(dictionaries[locale].reviewSession.start).disabled).toBe(true);
    expect(resume).not.toHaveBeenCalled();
    // A failed retry must not reveal the cached snapshot again.
    read.mockRejectedValueOnce(new ApiError(503, { status: 503, title: "Synthetic unavailable retry" }));
    await act(async () => button(dictionaries[locale].common.retry).click()); await flush();
    expect(container.querySelector(".review-pending")).toBeNull();
    const response = deferred<ReviewSession>(); read.mockReturnValueOnce(response.promise);
    await act(async () => button(dictionaries[locale].common.retry).click()); await flush();
    expect(container.querySelector(".review-pending")).toBeNull();
    await act(async () => response.resolve(initial)); await flush();
    expect(container.querySelector(".review-pending")).not.toBeNull();
    expect(container.querySelector("fieldset")?.disabled).toBe(false);
    expect(resume).not.toHaveBeenCalled();
  });
  it.each([401, 403, 404])("hides a recoverable checkpoint after HTTP %s", async (status) => {
    read.mockResolvedValue({ ...initial, status: "stalled", pending: null, resumable: true });
    const recover = vi.spyOn(api, "recoverReview");
    await show("project-a", "session-a", locale);
    expect(container.querySelector(".review-session-status")).not.toBeNull();
    read.mockRejectedValue(new ApiError(status, { status, title: "Synthetic refused GET" }));
    await act(async () => { await client.refetchQueries({ queryKey: ["review-session", "project-a", "session-a"] }); }); await flush();
    expect(container.querySelector(".review-session-status")).toBeNull();
    expect(container.textContent).not.toContain(locale === "kk" ? "Сессияны қалпына келтіру" : "Восстановить сессию");
    expect(recover).not.toHaveBeenCalled();
  });
});
