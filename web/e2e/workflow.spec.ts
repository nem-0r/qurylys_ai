import { test, expect, type Page, type TestInfo } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFile } from "node:fs/promises";
import { dictionaries } from "../src/lib/locale-store";
import type { ChatAnswer } from "../src/lib/api/chat-types";
import type { ExtractedField, Job, Project, UploadResponse } from "../src/lib/api/types";

const t = dictionaries.ru;
async function audit(page: Page, info: TestInfo, name: string) {
  await page.evaluate(() => document.fonts.ready);
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  await info.attach(`axe-${name}`, { body: JSON.stringify(result, null, 2), contentType: "application/json" });
  await page.screenshot({ path: info.outputPath(`${name}.png`), fullPage: true });
  expect(result.violations, `axe: ${name}`).toEqual([]);
}
async function checkedJson<T>(response: import("@playwright/test").Response): Promise<T> {
  expect(response.ok(), `${response.url()}: ${response.status()} ${await response.text()}`).toBe(true);
  return response.json() as Promise<T>;
}

test("real stack: synthetic PDF → evidence → approval → validation → assistant tool trace; axe on five pages", async ({ page }, info) => {
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));
  // Browser traffic must use the same-origin BFF and carry no backend credentials.
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (["8000", "8001"].includes(url.port)) failures.push(`Direct browser API request: ${url.origin}`);
    if (request.headers().authorization) failures.push("Browser exposed an Authorization header");
  });
  await page.goto("/projects");
  await expect(page.getByRole("button", { name: t.projects.new, exact: true })).toBeVisible();
  await audit(page, info, "projects-ru-light");
  await page.getByRole("button", { name: t.projects.new, exact: true }).click();
  const dialog = page.getByRole("dialog");
  const name = `E2E synthetic ${Date.now()}`;
  await dialog.getByLabel(t.common.name, { exact: true }).fill(name);
  await dialog.getByLabel(t.common.description, { exact: true }).fill("Synthetic Playwright contract; hosted calls disabled");
  const created = page.waitForResponse((r) => r.url().endsWith("/api/v1/projects") && r.request().method() === "POST");
  await dialog.getByRole("button", { name: t.common.create, exact: true }).click();
  const project = await checkedJson<Project>(await created);
  expect(project.allow_hosted_llm).toBe(false);
  await expect(dialog).toBeHidden();
  await page.getByRole("link", { name, exact: false }).filter({ has: page.locator("strong") }).click();
  await expect(page).toHaveURL(`/projects/${project.id}`);
  const uploaded = page.waitForResponse((r) => r.url().endsWith(`/projects/${project.id}/documents`) && r.request().method() === "POST");
  await page.getByLabel(t.projects.upload, { exact: true }).setInputFiles({
    name: "synthetic-e2e-contract.pdf", mimeType: "application/pdf", buffer: await readFile("public/demo-contract.pdf"),
  });
  const receipt = await checkedJson<UploadResponse>(await uploaded);
  await info.attach("synthetic-receipt", { body: JSON.stringify({ project_id: project.id, ...receipt }), contentType: "application/json" });
  let job: Job | undefined;
  await expect.poll(async () => {
    const response = await page.request.get(`/api/v1/jobs/${receipt.job_id}`);
    expect(response.ok()).toBe(true); job = await response.json() as Job;
    return ["PENDING", "QUEUED", "PROCESSING", "RETRYING"].includes(job.status) ? "live" : job.status;
  }, { timeout: 60_000, intervals: [250, 500, 1000] }).not.toBe("live");
  expect(job?.status, JSON.stringify(job)).toBe("COMPLETED");
  await audit(page, info, "workspace-ru-light");
  await page.getByRole("link", { name: "synthetic-e2e-contract.pdf", exact: false }).click();
  await expect(page).toHaveURL(`/analyzer?document=${receipt.document_id}`);
  const card = page.locator(".field-card").filter({ has: page.getByRole("heading", { name: t.fields.total_amount, exact: true }) });
  await expect(card.locator(".field-value")).not.toBeEmpty();
  await card.getByRole("button", { name: t.analyzer.source, exact: true }).click();
  const overlay = page.getByRole("img", { name: t.pdf.source });
  await expect(overlay).toBeVisible();
  const bounds = await overlay.boundingBox();
  expect(bounds?.width).toBeGreaterThan(0); expect(bounds?.height).toBeGreaterThan(0);
  await expect(page.locator(".pdf-stage")).toHaveAttribute("aria-busy", "false");
  const decision = page.waitForResponse((r) => r.url().includes("/fields/") && r.url().endsWith("/reviews") && r.request().method() === "POST");
  await card.getByRole("button", { name: t.analyzer.approve, exact: true }).click();
  await checkedJson(await decision);
  await expect(card.getByRole("button", { name: t.analyzer.approved, exact: true })).toBeDisabled();
  const fieldsResponse = await page.request.get(`/api/v1/documents/${receipt.document_id}/fields`);
  expect(fieldsResponse.ok()).toBe(true);
  const fields = (await fieldsResponse.json()).fields as ExtractedField[];
  expect(fields.find((field) => field.field_name === "total_amount")?.reviews.at(-1)?.action).toBe("approve");
  await audit(page, info, "analyzer-ru-light");
  // Client navigation retains the selected project; a full reload selects the first project.
  await page.locator('aside a[href="/validation"]').click();
  await expect(page.getByRole("heading", { level: 1, name: t.validation.title })).toBeVisible();
  const validation = page.waitForResponse((r) => r.url().includes(`/projects/${project.id}/`) && r.request().method() === "POST");
  await page.getByRole("button", { name: t.validation.start, exact: true }).click();
  await checkedJson(await validation);
  await expect(page.locator(".validation-run")).toContainText(t.validation.runStatuses.completed);
  await audit(page, info, "validation-ru-light");
  await page.locator('aside a[href="/assistant"]').click();
  await page.getByLabel(t.assistant.placeholder, { exact: true }).fill("Какие замечания есть в проекте? Используй list_findings.");
  const reply = page.waitForResponse((r) => r.url().endsWith(`/projects/${project.id}/chat`) && r.request().method() === "POST", { timeout: 75_000 });
  await page.getByRole("button", { name: t.assistant.send, exact: true }).click();
  const answer = await checkedJson<ChatAnswer>(await reply);
  await info.attach("assistant-response", { body: JSON.stringify(answer, null, 2), contentType: "application/json" });
  expect(answer.tool_trace.length, "Configure a local tool-capable model or the scripted fixture; no silent setup skip").toBeGreaterThan(0);
  expect(answer.tool_trace.some((entry) => entry.tool === "list_findings" && ["ok", "empty"].includes(entry.status))).toBe(true);
  await expect(page.locator(".answer-text")).not.toBeEmpty();
  await page.locator(".chat-trace summary").click();
  await expect(page.locator(".tool-call").first()).toBeVisible();
  await audit(page, info, "assistant-ru-light");
  // Same loaded data, both languages/themes; no duplicated writes or model calls.
  await page.evaluate(() => { document.documentElement.dataset.theme = "dark"; localStorage.setItem("qurylys-theme", "dark"); window.dispatchEvent(new Event("qurylys-theme")); });
  await page.getByLabel(t.settings.locale, { exact: true }).selectOption("kk");
  await expect(page.locator("html")).toHaveAttribute("lang", "kk");
  await audit(page, info, "assistant-kk-dark");
  for (const [href, label] of [["/validation", "validation"], ["/analyzer", "analyzer"], [`/projects/${project.id}`, "workspace"], ["/projects", "projects"]]) {
    if (label === "workspace") await page.locator('aside a[href="/projects"]').click();
    if (label === "workspace") await page.locator(`a[href="${href}"]`).filter({ has: page.locator("strong") }).click();
    else await page.locator(`aside a[href="${href}"]`).click();
    await expect(page.locator("main h1")).toBeVisible();
    if (label === "analyzer") await expect(page.locator(".pdf-stage")).toHaveAttribute("aria-busy", "false");
    await audit(page, info, `${label}-kk-dark`);
  }
  expect(failures).toEqual([]);
});
